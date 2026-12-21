"""Check learning, enforcement, matching, rate limits, export and the Falco cursor."""

import json
import tempfile
import tomllib
import unittest
from pathlib import Path
from unittest import mock

import egress_baseline as eb

HERE = Path(__file__).parent


def falco_line(image="ghcr.io/acme/app", ip="203.0.113.7", port=443, proto="tcp", name=""):
    """One Falco JSON record as the custom rule writes it."""
    return json.dumps(
        {
            "rule": "Egress watch outbound connect",
            "priority": "Notice",
            "tags": ["egress_watch"],
            "output_fields": {
                "container.name": "app",
                "container.image.repository": image,
                "fd.sip": ip,
                "fd.sport": port,
                "fd.l4proto": proto,
                "fd.sip.name": name or "<NA>",
                "proc.name": "curl",
            },
        }
    )


class Clock:
    """A settable clock."""

    def __init__(self, value=1_800_000_000.0):
        """Start at a fixed time."""
        self.value = value

    def __call__(self):
        """Return the current time."""
        return self.value


class Fixture(unittest.TestCase):
    """A temporary state directory and a Watcher factory."""

    def setUp(self):
        """Create paths and a clock."""
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.log = self.root / "falco.json"
        self.clock = Clock()

    def config(self, mode):
        """Settings as the Nix module writes them."""
        return {
            "mode": mode,
            "hostname": "rinoa",
            "falcoLog": str(self.log),
            "stateFile": str(self.root / "state.json"),
            "eventsFile": str(self.root / "events.json"),
            "allowlists": [],
        }

    def watcher(self, mode, tables=(), send=None, resolver=None):
        """Build a Watcher with an in-memory allowlist and fake DNS."""
        allowlist = eb.Allowlist(
            list(tables), resolver=resolver or (lambda name: set()), now=self.clock
        )
        return eb.Watcher(self.config(mode), allowlist, send=send, now=self.clock)

    def events(self):
        """Lines written to the events file."""
        path = self.root / "events.json"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


class LearnTest(Fixture):
    """Learn mode records pairs and never notifies."""

    def test_learn_records_each_new_pair_once(self):
        """A repeated pair updates counts; allowlisted pairs are not learned."""
        send = mock.Mock()
        watcher = self.watcher("learn", [{"image": "*", "dest": ["198.51.100.0/24"]}], send=send)
        self.log.write_text(
            falco_line()
            + "\n"
            + falco_line()
            + "\n"
            + falco_line(ip="198.51.100.9")
            + "\n"
            + falco_line(image="docker.io/library/postgres", ip="2001:db8::1", port=5432)
            + "\n"
        )
        watcher.poll()
        watcher.save(force=True)
        state = json.loads((self.root / "state.json").read_text())
        self.assertEqual(state["learned"]["ghcr.io/acme/app"]["203.0.113.7:443/tcp"]["count"], 2)
        self.assertIn("[2001:db8::1]:5432/tcp", state["learned"]["postgres"])
        self.assertNotIn("198.51.100.9:443/tcp", state["learned"]["ghcr.io/acme/app"])
        self.assertEqual([e["egress_watch"] for e in self.events()], ["learned", "learned"])
        send.assert_not_called()

    def test_cursor_resumes_skips_partial_lines_and_truncates(self):
        """Never read a half-written record; truncate Falco's file past the limit."""
        watcher = self.watcher("learn")
        watcher.config["truncateBytes"] = 10_000
        self.log.write_text("not json\n" + falco_line() + "\n" + falco_line(ip="203.0.113.8"))
        watcher.poll()
        self.assertEqual(len(self.events()), 1)
        with self.log.open("a") as output:
            output.write("\n")
        watcher.poll()
        self.assertEqual(len(self.events()), 2)
        again = self.watcher("learn")
        again.poll()
        self.assertEqual(len(self.events()), 2)
        with self.log.open("a") as output:
            output.write((falco_line(ip="203.0.113.9") + "\n") * 40)
        again.config["truncateBytes"] = 10_000
        again.poll()
        self.assertEqual(self.log.stat().st_size, 0)
        self.assertEqual(again.state["cursor"]["offset"], 0)
        self.assertEqual(len(self.events()), 3)


class EnforceTest(Fixture):
    """Enforce mode reports pairs outside the allowlist once a day."""

    def test_enforce_reports_unknown_and_rate_limits_per_day(self):
        """One event and one Gotify message per (image, destination) per day."""
        send = mock.Mock()
        watcher = self.watcher(
            "enforce",
            [{"image": "ghcr.io/acme/*", "dest": ["203.0.113.7"], "ports": [443]}],
            send=send,
        )
        self.log.write_text(
            falco_line()
            + "\n"
            + falco_line(port=8443)
            + "\n"
            + falco_line(port=8443)
            + "\n"
            + falco_line(image="other/app")
            + "\n"
        )
        watcher.poll()
        self.assertEqual(send.call_count, 2)
        reported = {(e["image"], e["dest_port"]) for e in self.events()}
        self.assertEqual(reported, {("ghcr.io/acme/app", 8443), ("other/app", 443)})
        self.assertIn("8443", send.call_args_list[0].args[0]["message"])
        self.clock.value += 3600
        with self.log.open("a") as output:
            output.write(falco_line(port=8443) + "\n")
        watcher.poll()
        self.assertEqual(send.call_count, 2)
        self.clock.value += eb.DAY
        with self.log.open("a") as output:
            output.write(falco_line(port=8443) + "\n")
        watcher.poll()
        self.assertEqual(send.call_count, 3)
        self.assertEqual(len(self.events()), 3)

    def test_rate_limit_survives_restart_and_failed_delivery_is_retried(self):
        """A restart does not repeat a report; a failed send stays queued."""
        send = mock.Mock(side_effect=OSError("offline"))
        watcher = self.watcher("enforce", send=send)
        self.log.write_text(falco_line() + "\n")
        watcher.poll()
        self.assertEqual(len(watcher.state["pending"]), 1)
        send.side_effect = None
        restarted = self.watcher("enforce", send=send)
        self.assertEqual(len(restarted.state["pending"]), 1)
        with self.log.open("a") as output:
            output.write(falco_line() + "\n")
        restarted.poll()
        # Two failed attempts before the restart, then one delivery.
        self.assertEqual(send.call_count, 3)
        self.assertEqual(restarted.state["pending"], [])
        self.assertEqual(len(self.events()), 1)

    def test_gotify_request_keeps_token_out_of_url(self):
        """Use the Gotify header, as the Suricata bridge does."""
        with mock.patch("egress_baseline.request.urlopen") as urlopen:
            eb.notify({"title": "t", "message": "m"}, "http://gotify/", "secret")
            req = urlopen.call_args.args[0]
            self.assertEqual(req.full_url, "http://gotify/message")
            self.assertEqual(req.get_header("X-gotify-key"), "secret")
            self.assertNotIn("secret", req.data.decode())


class MatchTest(Fixture):
    """Wildcards, CIDRs, ports, protocols and resolved names."""

    def connection(self, image="ghcr.io/acme/app", ip="203.0.113.7", port=443, **kw):
        """Build a connection."""
        return eb.Connection(image, "app", ip, port, kw.get("proto", "tcp"), kw.get("name", ""))

    def test_wildcards_and_networks(self):
        """Image globs, CIDRs of both families, ports, protocol and "*"."""
        allowlist = eb.Allowlist(
            [
                {"image": ["ghcr.io/acme/*"], "dest": ["203.0.113.0/24", "2001:db8::/32"]},
                {
                    "image": "cloudflare/cloudflared",
                    "dest": ["198.41.192.0/24"],
                    "ports": [7844],
                    "proto": ["tcp", "udp"],
                },
                {"image": "docker", "dest": ["*"]},
            ],
            resolver=lambda name: set(),
        )
        self.assertTrue(allowlist.allows(self.connection()))
        self.assertTrue(allowlist.allows(self.connection(ip="2001:db8::5")))
        self.assertFalse(allowlist.allows(self.connection(image="ghcr.io/evil/app")))
        tunnel = "cloudflare/cloudflared"
        self.assertTrue(
            allowlist.allows(self.connection(tunnel, "198.41.192.7", 7844, proto="udp"))
        )
        self.assertFalse(allowlist.allows(self.connection(tunnel, "198.41.192.7", 443)))
        self.assertTrue(allowlist.allows(self.connection("docker", "192.0.2.1", 22)))
        self.assertEqual(eb.normalize_image("docker.io/library/docker"), "docker")

    def test_names_resolve_and_wildcard_names_need_a_known_name(self):
        """Exact names match resolved addresses; *.suffix matches known names only."""
        answers = {"registry-1.docker.io": {"192.0.2.10"}}
        allowlist = eb.Allowlist(
            [
                {"image": "*", "dest": ["registry-1.docker.io"], "ports": [443]},
                {"image": "*", "dest": ["*.tailscale.com"]},
                {"image": "acme/web", "dest": ["*.docker.io"]},
            ],
            resolver=lambda name: answers.get(name, set()),
            now=self.clock,
        )
        self.assertTrue(allowlist.check(self.connection(ip="192.0.2.10")))
        self.assertFalse(allowlist.check(self.connection(ip="192.0.2.11")))
        self.assertTrue(
            allowlist.check(self.connection(ip="192.0.2.12", name="derp1.tailscale.com"))
        )
        self.assertFalse(
            allowlist.check(self.connection(ip="192.0.2.12", name="tailscale.com.evil"))
        )
        # A name learned from an exact entry also satisfies a wildcard for that image.
        self.assertTrue(allowlist.check(self.connection("acme/web", "192.0.2.10", 80)))
        # An address that rotates out of DNS stays allowed for a week, then expires.
        answers["registry-1.docker.io"] = {"192.0.2.20"}
        self.clock.value += eb.RESOLVE_EVERY
        self.assertTrue(allowlist.check(self.connection(ip="192.0.2.10")))
        self.assertTrue(allowlist.check(self.connection(ip="192.0.2.20")))
        self.clock.value += eb.RESOLVED_KEEP + eb.RESOLVE_EVERY
        allowlist.refresh()
        self.assertFalse(allowlist.allows(self.connection(ip="192.0.2.10")))

    def test_bad_entries_are_rejected(self):
        """Typos in keys or destinations fail at start, not silently."""
        for table in [
            {"image": "*", "dest": ["exa mple.com"]},
            {"image": "*", "dests": ["*"]},
            {"dest": ["*"]},
        ]:
            with self.assertRaises(ValueError):
                eb.Allowlist([table])


class ExportTest(Fixture):
    """The export is TOML that the allowlist loader accepts."""

    def test_export_round_trips_and_skips_allowed_pairs(self):
        """Exported tables parse, cover the learned pairs and omit allowed ones."""
        watcher = self.watcher("learn")
        self.log.write_text(
            falco_line(name="api.acme.test")
            + "\n"
            + falco_line(ip="203.0.113.8")
            + "\n"
            + falco_line(ip="2001:db8::1", proto="udp", port=53)
            + "\n"
        )
        watcher.poll()
        allowlist = eb.Allowlist([{"image": "*", "dest": ["203.0.113.8"]}])
        text = eb.export(watcher.state, allowlist, "rinoa")
        self.assertIn("api.acme.test", text)
        self.assertNotIn('"203.0.113.8"', text)
        tables = tomllib.loads(text)["allow"]
        self.assertEqual(len(tables), 2)
        merged = eb.Allowlist(tables)
        for line in self.log.read_text().splitlines():
            self.assertTrue(
                merged.allows(eb.parse_event(line)) or allowlist.allows(eb.parse_event(line))
            )

    def test_shipped_allowlists_parse(self):
        """The common seed file is valid."""
        seed = eb.Allowlist.load([HERE / "allowlist-common.toml"], resolver=lambda n: set())
        dind = eb.Connection("docker", "forgejo-dind", "192.0.2.1", 22, "tcp")
        self.assertTrue(seed.allows(dind))


if __name__ == "__main__":
    unittest.main()
