"""Check the pinned RustDesk install script."""

import subprocess
import unittest

from modules.linux.programs.rustdesk import SHA256, URL, VERSION, install_script


class InstallScriptTest(unittest.TestCase):
    """The script pins one release and verifies it before installing."""

    def test_url_matches_version(self):
        """The download URL names the pinned release."""
        self.assertIn(f"/{VERSION}/rustdesk-{VERSION}-x86_64.deb", URL)

    def test_sha256_is_well_formed(self):
        """The pinned digest is 64 lowercase hex characters."""
        self.assertRegex(SHA256, r"^[0-9a-f]{64}$")

    def test_verifies_before_installing(self):
        """The checksum check comes before apt installs the package."""
        script = install_script()
        self.assertLess(script.index("sha256sum -c"), script.index("apt-get install"))

    def test_skips_when_version_installed(self):
        """An installed pinned version exits before any download."""
        script = install_script()
        self.assertLess(script.index("exit 0"), script.index("curl"))

    def test_script_is_valid_shell(self):
        """The script parses with sh."""
        subprocess.run(["sh", "-n", "-c", install_script()], check=True)


if __name__ == "__main__":
    unittest.main()
