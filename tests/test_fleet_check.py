"""Check the fleet check's report rules: host lines, issues, and the pwn.watch filter."""

import datetime as dt
import importlib.util
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "modules/linux/services/fleet_check/fleet_check.py"
spec = importlib.util.spec_from_file_location("fleet_check", SCRIPT)
assert spec is not None and spec.loader is not None
fleet = importlib.util.module_from_spec(spec)
sys.modules["fleet_check"] = fleet
spec.loader.exec_module(fleet)

NOW = dt.datetime(2026, 12, 23, 7, 0)


class CheckHostTest(unittest.TestCase):
    """One line per host; issues only from the fixed rules."""

    def test_unreachable_host_is_an_issue(self):
        """Unreachable host is an issue."""
        issues = []
        self.assertEqual(fleet.check_host("cloud", None, NOW, issues), "cloud: can't connect")
        self.assertEqual(issues, ["cloud: can't connect over SSH."])

    def test_healthy_debian_host(self):
        """Healthy debian host."""
        issues = []
        facts = {
            "os": ["Debian GNU/Linux 13 (trixie)"],
            "security": ["0"],
            "unattended": ["yes"],
            "disk": ["60 /", "12 /boot"],
        }
        line = fleet.check_host("barrett", facts, NOW, issues)
        self.assertEqual(line, "barrett: Debian GNU/Linux 13, 0 security updates, disk 60%")
        self.assertEqual(issues, [])

    def test_missing_unattended_upgrades_and_full_disk(self):
        """Missing unattended upgrades and full disk."""
        issues = []
        facts = {"os": ["Ubuntu"], "security": ["3"], "unattended": ["no"], "disk": ["91 /data"]}
        fleet.check_host("terra", facts, NOW, issues)
        self.assertEqual(len(issues), 2)
        self.assertIn("3 waiting", issues[0])
        self.assertEqual(issues[1], "terra: /data is 91% full.")

    def test_stale_nixos_rebuild(self):
        """Stale nixos rebuild."""
        issues = []
        old = int((NOW - dt.timedelta(days=20)).timestamp())
        facts = {"os": ["NixOS 27.05 (Xantusia)"], "rebuilt": [str(old)], "disk": ["40 /"]}
        line = fleet.check_host("tidus", facts, NOW, issues)
        self.assertTrue(line.startswith("tidus: NixOS 27.05, rebuilt 3 Dec"))
        self.assertEqual(issues, ["tidus: last rebuilt 20 days ago."])

    def test_only_unexpected_stopped_vms_are_issues(self):
        """Only unexpected stopped vms are issues."""
        issues = []
        facts = {"os": ["Debian"], "vm": ["garnet stopped", "mog running", "barrett stopped"]}
        line = fleet.check_host("locke", facts, NOW, issues)
        self.assertIn("1 of 3 VMs running", line)
        self.assertEqual(issues, ["locke: VM barrett is stopped."])


class BarrettTest(unittest.TestCase):
    """VPN, qBittorrent and stalled downloads."""

    def test_stalled_download_and_vpn_down(self):
        """Stalled download and vpn down."""
        issues = []
        torrents = [{"name": "a", "state": "stalledDL"}, {"name": "b", "state": "stalledUP"}]
        facts = {
            "vpn": ["Disconnected"],
            "qbittorrent": ["active"],
            "torrents": [json.dumps(torrents)],
        }
        line = fleet.check_barrett(facts, issues)
        self.assertIn("2 torrents, 1 stalled", line)
        self.assertEqual(len(issues), 2)


class PwnFilterTest(unittest.TestCase):
    """Only software the fleet runs counts."""

    def test_fleet_software_matches(self):
        """Fleet software matches."""
        self.assertTrue(fleet.fleet_relevant({"node"}, "node.js 26.x (v8 json parser)"))
        self.assertTrue(fleet.fleet_relevant({"forgejo"}, ""))

    def test_language_and_incident_tags_do_not_match(self):
        """Language and incident tags do not match."""
        self.assertFalse(fleet.fleet_relevant({"python", "auth-bypass"}, "agenta (self-hosted)"))
        self.assertFalse(fleet.fleet_relevant({"cisa-kev", "rce"}, "ping identity pingam"))

    def test_name_inside_another_word_does_not_match(self):
        """Name inside another word does not match."""
        self.assertFalse(fleet.fleet_relevant(set(), "phoenix framework"))


if __name__ == "__main__":
    unittest.main()
