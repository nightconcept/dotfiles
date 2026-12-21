"""Check the nightly image scan: diff, escalation, priority, ignores and digest pins."""

import datetime as dt
import importlib.util
import json
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "modules/nixos/services/image-scan/image_scan.py"
spec = importlib.util.spec_from_file_location("image_scan", SCRIPT)
assert spec is not None and spec.loader is not None
scan = importlib.util.module_from_spec(spec)
sys.modules["image_scan"] = scan
spec.loader.exec_module(scan)

CONTAINERS = ROOT / "modules/nixos/services/docker/containers"
PINNED = ("cloudflare-tunnel", "traefik", "vaultwarden", "forgejo")


def finding(cve, severity="HIGH", pkg="openssl", score=7.5, fixed="1.0.1"):
    """A fixable finding with defaults."""
    return scan.Finding(cve, pkg, severity, "1.0.0", fixed, score)


def run_nights(nights, container="sonarr", watchtower=True, public=False):
    """Runs diff for each night's findings, carrying state; returns each night's reports."""
    state = {}
    out = []
    for findings in nights:
        reports, records = scan.diff(
            state,
            {container: findings},
            {container} if watchtower else set(),
            {container} if public else set(),
        )
        state = {"containers": records}
        out.append(reports)
    return out


class ParseTrivyTest(unittest.TestCase):
    """parse_trivy keeps fixable HIGH and CRITICAL findings, worst first."""

    def test_filters_and_orders(self):
        """Unfixed and MEDIUM findings are dropped; CRITICAL sorts before HIGH."""
        report = {
            "Results": [
                {
                    "Vulnerabilities": [
                        {
                            "VulnerabilityID": "CVE-1",
                            "PkgName": "a",
                            "Severity": "HIGH",
                            "FixedVersion": "2",
                            "CVSS": {"nvd": {"V3Score": 8.1}},
                        },
                        {"VulnerabilityID": "CVE-2", "PkgName": "b", "Severity": "HIGH"},
                        {
                            "VulnerabilityID": "CVE-3",
                            "PkgName": "c",
                            "Severity": "MEDIUM",
                            "FixedVersion": "2",
                        },
                        {
                            "VulnerabilityID": "CVE-4",
                            "PkgName": "d",
                            "Severity": "CRITICAL",
                            "FixedVersion": "3",
                        },
                    ]
                },
                {"Target": "no vulnerabilities"},
            ]
        }
        self.assertEqual([f.cve for f in scan.parse_trivy(report)], ["CVE-4", "CVE-1"])

    def test_duplicate_package_counted_once(self):
        """The same CVE in the same package from two results is one finding."""
        vuln = {"VulnerabilityID": "CVE-1", "PkgName": "a", "Severity": "HIGH", "FixedVersion": "2"}
        report = {"Results": [{"Vulnerabilities": [vuln]}, {"Vulnerabilities": [vuln]}]}
        self.assertEqual(len(scan.parse_trivy(report)), 1)


class ContainerTest(unittest.TestCase):
    """Docker inspect parsing and per-image grouping."""

    def test_watchtower_label(self):
        """Only the label value "true" marks a Watchtower container."""
        base = {"Name": "/traefik", "Image": "sha256:aa", "Config": {"Image": "traefik:v3"}}
        on = dict(base, Config={"Image": "x", "Labels": {scan.WATCHTOWER_LABEL: "true"}})
        off = dict(base, Config={"Image": "x", "Labels": {scan.WATCHTOWER_LABEL: "false"}})
        self.assertEqual(scan.parse_container(base).name, "traefik")
        self.assertFalse(scan.parse_container(base).watchtower)
        self.assertTrue(scan.parse_container(on).watchtower)
        self.assertFalse(scan.parse_container(off).watchtower)

    def test_one_scan_per_image(self):
        """Two containers on one image ID share one scan."""
        a = scan.Container("a", "img:1", "sha256:1", False)
        b = scan.Container("b", "img:1", "sha256:1", False)
        c = scan.Container("c", "img:2", "sha256:2", False)
        groups = scan.group_by_image([c, b, a])
        self.assertEqual(
            {k: [x.name for x in v] for k, v in groups.items()},
            {"sha256:1": ["a", "b"], "sha256:2": ["c"]},
        )


class DiffTest(unittest.TestCase):
    """Only findings that are new since the last run are reported."""

    def test_first_run_reports_everything(self):
        """With no state, every finding is new."""
        (reports,) = run_nights([[finding("CVE-1"), finding("CVE-2")]], watchtower=False)
        self.assertEqual(len(reports), 1)
        self.assertEqual(len(reports[0].new), 2)

    def test_second_run_reports_only_new(self):
        """A finding seen last night is not reported again; a new one is."""
        _, second = run_nights(
            [[finding("CVE-1")], [finding("CVE-1"), finding("CVE-2")]], watchtower=False
        )
        self.assertEqual([f.cve for r in second for f in r.new], ["CVE-2"])

    def test_nothing_new_sends_nothing(self):
        """Identical nights produce no report and no message."""
        _, second = run_nights([[finding("CVE-1")]] * 2, watchtower=False)
        self.assertEqual(second, [])
        self.assertIsNone(scan.build_message("rinoa", second, [], []))

    def test_same_cve_other_package_is_new(self):
        """The key is CVE and package, so a second package with the CVE is new."""
        _, second = run_nights(
            [[finding("CVE-1", pkg="a")], [finding("CVE-1", pkg="a"), finding("CVE-1", pkg="b")]],
            watchtower=False,
        )
        self.assertEqual([f.pkg for r in second for f in r.new], ["b"])

    def test_fixed_then_back_is_new(self):
        """A finding that went away and came back is new again."""
        nights = run_nights([[finding("CVE-1")], [], [finding("CVE-1")]], watchtower=False)
        self.assertEqual(len(nights[2]), 1)

    def test_failed_scan_reports_nothing(self):
        """A container missing from tonight's results is not diffed."""
        reports, records = scan.diff(
            {"containers": {"x": {"CVE-1|a": {"nights": 1}}}}, {}, set(), set()
        )
        self.assertEqual((reports, records), ([], {}))


class WatchtowerEscalationTest(unittest.TestCase):
    """Watchtower images: pending first, escalate if still there on night 3."""

    def test_first_night_is_pending(self):
        """A new finding in a Watchtower container is marked pending at low priority."""
        (reports,) = run_nights([[finding("CVE-1", "CRITICAL")]], public=True)
        self.assertTrue(reports[0].pending)
        self.assertEqual(reports[0].priority, scan.PRIORITY_PENDING)
        self.assertIn("auto-update pending", scan.format_line(reports[0], 3))

    def test_escalates_on_third_night_only(self):
        """The finding is reported again on night 3, and not on nights 2 or 4."""
        nights = run_nights([[finding("CVE-1")]] * 4)
        self.assertEqual([len(n) for n in nights], [1, 0, 1, 0])
        self.assertTrue(nights[2][0].escalated)
        self.assertEqual(nights[2][0].priority, scan.PRIORITY_NORMAL)

    def test_update_fixes_it_no_escalation(self):
        """If Watchtower's update removes the finding, nothing escalates."""
        nights = run_nights([[finding("CVE-1")], [finding("CVE-1")], []])
        self.assertEqual(nights[2], [])

    def test_public_critical_escalates_high(self):
        """A surviving fixable CRITICAL in a public container gets the top priority."""
        nights = run_nights([[finding("CVE-1", "CRITICAL")]] * 3, container="traefik", public=True)
        self.assertEqual(nights[2][0].priority, scan.PRIORITY_PUBLIC_CRITICAL)

    def test_not_watchtower_never_escalates(self):
        """Without Watchtower the finding is reported once, on the first night."""
        nights = run_nights([[finding("CVE-1")]] * 3, watchtower=False)
        self.assertEqual([len(n) for n in nights], [1, 0, 0])


class PriorityTest(unittest.TestCase):
    """Public containers with a fixable CRITICAL raise the priority."""

    def test_public_critical(self):
        """Public and CRITICAL: top priority, marked PUBLIC."""
        (reports,) = run_nights(
            [[finding("CVE-1", "CRITICAL")]], container="vaultwarden", watchtower=False, public=True
        )
        title, body, priority = scan.build_message("rinoa", reports, [], [])
        self.assertEqual(priority, scan.PRIORITY_PUBLIC_CRITICAL)
        self.assertTrue(body.startswith("PUBLIC vaultwarden: 1 CVE (1 critical)"))
        self.assertEqual(title, "rinoa: 1 new image CVEs")

    def test_public_high_is_normal(self):
        """Public but only HIGH: normal priority."""
        (reports,) = run_nights([[finding("CVE-1")]], watchtower=False, public=True)
        self.assertEqual(scan.build_message("rinoa", reports, [], [])[2], scan.PRIORITY_NORMAL)

    def test_private_critical_is_normal(self):
        """CRITICAL in a LAN-only container: normal priority."""
        (reports,) = run_nights([[finding("CVE-1", "CRITICAL")]], watchtower=False)
        self.assertEqual(reports[0].priority, scan.PRIORITY_NORMAL)

    def test_message_takes_highest(self):
        """One message per host carries the highest line priority, highest first."""
        pending = scan.ContainerReport("sonarr", [finding("CVE-1")], pending=True)
        public = scan.ContainerReport("traefik", [finding("CVE-2", "CRITICAL")], public=True)
        _, body, priority = scan.build_message("rinoa", [pending, public], [], [])
        self.assertEqual(priority, scan.PRIORITY_PUBLIC_CRITICAL)
        self.assertTrue(body.startswith("PUBLIC traefik"))

    def test_top_cve_and_fixed_version(self):
        """The line names the worst CVE and its fixed version."""
        report = scan.ContainerReport(
            "seerr",
            [finding("CVE-1", score=7.0), finding("CVE-2", score=8.8, pkg="zlib", fixed="1.3")],
        )
        self.assertIn("top CVE-2 (HIGH) in zlib 1.0.0, fixed in 1.3", scan.format_line(report, 3))

    def test_long_message_is_capped(self):
        """Many containers are cut to MAX_MESSAGE_LINES lines."""
        reports = [scan.ContainerReport(f"c{i}", [finding("CVE-1")]) for i in range(100)]
        _, body, _ = scan.build_message("rinoa", reports, [], [])
        self.assertEqual(len(body.splitlines()), scan.MAX_MESSAGE_LINES)
        self.assertIn("61 more", body)


class IgnoreTest(unittest.TestCase):
    """ignore.nix entries need a reason and an expiry; expired ones are flagged."""

    TODAY = dt.date(2026, 12, 21)

    def test_valid(self):
        """A complete entry has no problems."""
        entries = {"CVE-2026-1": {"reason": "LAN only", "expires": "2027-01-01"}}
        self.assertEqual(scan.validate_ignores(entries), [])

    def test_missing_reason_or_expiry(self):
        """Missing reason and a malformed date are both reported."""
        problems = scan.validate_ignores({"CVE-1": {"reason": " ", "expires": "soon"}})
        self.assertEqual(len(problems), 2)

    def test_expired(self):
        """Only dates before today are expired; today itself still applies."""
        entries = {
            "CVE-A": {"reason": "r", "expires": "2026-12-20"},
            "CVE-B": {"reason": "r", "expires": "2026-12-21"},
            "CVE-C": {"reason": "r", "expires": "2027-01-01"},
        }
        self.assertEqual(scan.expired_ignores(entries, self.TODAY), ["CVE-A"])

    def test_expired_alone_sends_message(self):
        """An expired ignore is worth a message even with no new CVEs."""
        title, body, _ = scan.build_message("aerith", [], ["CVE-A"], [])
        self.assertIn("image scan check", title)
        self.assertIn("ignore expired: CVE-A", body)

    def test_render_trivyignore(self):
        """The YAML has id, statement and expired_at, with quoting escaped."""
        text = scan.render_trivyignore(
            {"CVE-1": {"reason": 'say "hi"', "expires": "2027-01-01", "purls": ["pkg:x/y"]}}
        )
        self.assertIn('  - id: "CVE-1"\n', text)
        self.assertIn('    statement: "say \\"hi\\""\n', text)
        self.assertIn("    expired_at: 2027-01-01\n", text)
        self.assertIn('      - "pkg:x/y"\n', text)

    def test_render_empty(self):
        """An empty list renders a valid empty document."""
        self.assertTrue(scan.render_trivyignore({}).endswith("vulnerabilities: []\n"))

    def test_repo_ignore_list_is_valid(self):
        """ignore.nix itself passes validation (when nix is available)."""
        import shutil
        import subprocess

        if not shutil.which("nix"):
            self.skipTest("nix not installed")
        out = subprocess.run(
            ["nix", "eval", "--json", "--file", str(SCRIPT.parent / "ignore.nix")],
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        self.assertEqual(scan.validate_ignores(json.loads(out)), [])


class DigestPinTest(unittest.TestCase):
    """The four internet-facing images are pinned, off Watchtower, and Renovate reads them."""

    def setUp(self):
        """Loads renovate.json's regex manager."""
        config = json.loads((ROOT / "renovate.json").read_text())
        (self.manager,) = config["customManagers"]
        self.patterns = [re.compile(p.strip("/")) for p in self.manager["managerFilePatterns"]]
        self.matchers = [re.compile(m.replace("(?<", "(?P<")) for m in self.manager["matchStrings"]]

    def _deps(self, path):
        text = path.read_text()
        return [m.groupdict() for matcher in self.matchers for m in matcher.finditer(text)]

    def test_each_pinned_compose_has_one_digest(self):
        """Each compose file pins its public image with a tag and a sha256 digest."""
        for name in PINNED:
            path = CONTAINERS / name / "docker-compose.yml"
            rel = str(path.relative_to(ROOT))
            with self.subTest(container=name):
                self.assertTrue(any(p.search(rel) for p in self.patterns), rel)
                deps = self._deps(path)
                self.assertEqual(len(deps), 1, deps)
                self.assertRegex(deps[0]["currentDigest"], r"^sha256:[0-9a-f]{64}$")
                self.assertTrue(deps[0]["currentValue"])

    def test_pinned_images_are_off_watchtower(self):
        """Watchtower must not replace an image Renovate pins."""
        for name in PINNED:
            text = (CONTAINERS / name / "docker-compose.yml").read_text()
            match = re.search(rf"^  {name}:\n((?:    .*\n|\s*\n)+)", text, re.M)
            assert match is not None, name
            block = match.group(1)
            with self.subTest(container=name):
                self.assertIn("@sha256:", block)
                self.assertNotIn(f"{scan.WATCHTOWER_LABEL}=true", block)

    def test_nix_style_reference_matches(self):
        """The .nix form of an image reference is read too."""
        line = 'image = "traefik:v3.8.3@sha256:' + "a" * 64 + '";'
        deps = [m.groupdict() for matcher in self.matchers for m in matcher.finditer(line)]
        self.assertEqual(deps[0]["depName"], "traefik")
        self.assertEqual(deps[0]["currentValue"], "v3.8.3")

    def test_unpinned_image_is_not_matched(self):
        """A tag without a digest is left alone."""
        deps = [m for matcher in self.matchers for m in matcher.finditer("image: postgres:16")]
        self.assertEqual(deps, [])


if __name__ == "__main__":
    unittest.main()
