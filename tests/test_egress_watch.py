"""Check the rendered egress-watch settings and units for pyinfra hosts."""

import json
import sys
import tomllib
import unittest

from modules.linux.services.egress_watch import FALCO_LOG, SOURCE, EgressWatchModule

sys.path.insert(0, str(SOURCE))
import egress_baseline  # noqa: E402


class EgressWatchModuleTest(unittest.TestCase):
    """The pyinfra module writes what egress_baseline.py and Falco expect."""

    def test_learn_config_has_no_token_and_loads_host_allowlist(self):
        """Learn mode needs no Gotify token; terra's allowlist is merged after the seed."""
        config = EgressWatchModule(host="terra").config()
        self.assertEqual(config["mode"], "learn")
        self.assertIsNone(config["gotifyTokenFile"])
        self.assertEqual(config["allowlists"][-1], "/etc/egress-watch/allowlist.toml")
        self.assertEqual(config["falcoLog"], FALCO_LOG)
        path = SOURCE.parents[3] / "hosts/linux/terra/egress-allowlist.toml"
        self.assertNotIn("allow", tomllib.loads(path.read_text()))

    def test_enforce_config_reads_token_and_rejects_bad_mode(self):
        """Enforce mode names the hand-made token file."""
        config = EgressWatchModule(host="terra", mode="enforce").config()
        self.assertEqual(config["gotifyTokenFile"], "/etc/egress-watch/gotify.token")
        with self.assertRaises(ValueError):
            EgressWatchModule(host="terra", mode="block")

    def test_falco_writes_the_file_the_watch_reads_and_loads_only_our_rules(self):
        """Falco's output file and rules match the shared NixOS module files."""
        falco = EgressWatchModule.falco_config()
        self.assertEqual(falco["file_output"]["filename"], FALCO_LOG)
        self.assertEqual(
            falco["rules_files"], ["/usr/local/lib/egress-watch/falco_egress_rules.yaml"]
        )
        self.assertFalse(falco["stdout_output"]["enabled"])
        self.assertIn(egress_baseline.RULE_TAG, (SOURCE / "falco_egress_rules.yaml").read_text())
        json.dumps(falco)

    def test_units_are_limited(self):
        """Both units carry memory limits; the watch runs without capabilities."""
        units = EgressWatchModule(host="terra").units()
        self.assertIn("MemoryMax=512M", units["egress-watch-falco.service"])
        self.assertIn("MemoryMax=256M", units["egress-watch.service"])
        self.assertIn("CapabilityBoundingSet=\n", units["egress-watch.service"])


if __name__ == "__main__":
    unittest.main()
