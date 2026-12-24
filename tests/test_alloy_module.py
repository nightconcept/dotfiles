"""Check the Alloy agent configuration rendered for pyinfra hosts."""

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from modules.linux.services.alloy import FRAGMENTS, render_config, render_defaults

ALLOWED_LABELS = {"host", "source", "unit", "container", "level"}


def _alloy_binary():
    """Return an alloy binary from $ALLOY_BIN or PATH, or None."""
    return os.environ.get("ALLOY_BIN") or shutil.which("alloy")


class RenderConfigTest(unittest.TestCase):
    """The rendered config pushes to Loki and reads the right sources."""

    def test_journal_only_by_default(self):
        """A host without Docker reads the journal and nothing else."""
        config = render_config()
        self.assertIn('url = "http://192.168.1.110:3100/loki/api/v1/push"', config)
        self.assertIn('loki.source.journal "journal"', config)
        self.assertNotIn("loki.source.docker", config)

    def test_docker_adds_docker_source(self):
        """Docker hosts also read container logs, dropping old history."""
        config = render_config(docker=True)
        self.assertIn('loki.source.docker "docker"', config)
        self.assertIn('older_than          = "12h"', config)

    def test_url_trailing_slash(self):
        """A trailing slash on the Loki URL does not double the separator."""
        config = render_config("http://loki.example:3100/")
        self.assertIn('url = "http://loki.example:3100/loki/api/v1/push"', config)

    def test_defaults_keep_ui_on_loopback(self):
        """The Alloy UI and health endpoint listen on loopback only."""
        defaults = render_defaults()
        self.assertIn("--server.http.listen-addr=127.0.0.1:12345", defaults)
        self.assertIn('CONFIG_FILE="/etc/alloy/config.alloy"', defaults)


class LabelHygieneTest(unittest.TestCase):
    """Fragments only create the agreed low-cardinality labels."""

    def test_target_labels(self):
        """Relabel rules write only host, source, unit, container and level."""
        for fragment in FRAGMENTS.glob("*.alloy"):
            text = fragment.read_text()
            targets = set(re.findall(r'target_label\s*=\s*"([^"]+)"', text))
            with self.subTest(fragment=fragment.name):
                self.assertLessEqual(targets, ALLOWED_LABELS)


@unittest.skipUnless(_alloy_binary(), "alloy binary not found (set ALLOY_BIN)")
class AlloyValidateTest(unittest.TestCase):
    """The rendered configs pass `alloy validate`."""

    def _validate(self, config):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.alloy"
            path.write_text(config)
            return subprocess.run(
                [_alloy_binary(), "validate", str(path)],
                capture_output=True,
                text=True,
                check=False,
            )

    def test_journal_config_validates(self):
        """The journal-only config is valid."""
        result = self._validate(render_config())
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_docker_config_validates(self):
        """The journal and Docker config is valid."""
        result = self._validate(render_config(docker=True))
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
