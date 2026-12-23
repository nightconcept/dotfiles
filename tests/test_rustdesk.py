"""Check the pinned RustDesk install script."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from modules.linux.programs.rustdesk import (
    SERVER_OPTIONS,
    SHA256,
    URL,
    VERSION,
    install_script,
    options_script,
    password_script,
)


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


class OptionsScriptTest(unittest.TestCase):
    """The options script sets only what differs and never sets a password."""

    def test_sets_server_options(self):
        """Every server option is set through rustdesk --option."""
        script = options_script()
        for name, value in SERVER_OPTIONS.items():
            self.assertIn(f"rustdesk --option '{name}' '{value}'", script)

    def test_checks_before_setting(self):
        """Each option is read first so a repeat deploy changes nothing."""
        script = options_script()
        self.assertEqual(script.count("rustdesk --option '"), 2 * len(SERVER_OPTIONS))

    def test_waits_for_service(self):
        """The script waits for the service before setting options."""
        script = options_script()
        self.assertLess(script.index("--get-id"), script.index("--option"))

    def test_no_password(self):
        """The options script never touches the password."""
        self.assertNotIn("--password", options_script())

    def test_script_is_valid_shell(self):
        """The script parses with sh."""
        subprocess.run(["sh", "-n", "-c", options_script()], check=True)


class PasswordScriptTest(unittest.TestCase):
    """The password comes from SOPS and is set only when it changes."""

    def setUp(self):
        """Render the script for a sample home directory."""
        self.script = password_script("/home/danny")

    def test_reads_from_sops(self):
        """The script decrypts services/rustdesk/password with the user's age key."""
        self.assertIn('["services"]["rustdesk"]["password"]', self.script)
        self.assertIn("/home/danny/.config/sops/age/keys.txt", self.script)

    def test_no_secret_in_script(self):
        """Only a decrypt command is present, never a literal password."""
        self.assertNotRegex(self.script, r"--password '[^']")

    def test_skips_when_unchanged(self):
        """The hash marker is compared before rustdesk is called."""
        self.assertLess(
            self.script.index('$want" ] && exit 0'),
            self.script.index("rustdesk --password"),
        )

    def test_behaviour_with_stub_tools(self):
        """With stub sops and rustdesk: sets once, skips when unchanged, warns when missing."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            (home / ".nix-profile/bin").mkdir(parents=True)
            (home / "git/dotfiles/modules/nixos/security/sops").mkdir(parents=True)
            sops = home / ".nix-profile/bin/sops"
            sops.write_text('#!/bin/sh\n[ -f "$0.secret" ] && cat "$0.secret" || exit 1\n')
            bin_dir = root / "bin"
            bin_dir.mkdir()
            calls = root / "calls"
            (bin_dir / "rustdesk").write_text(f'#!/bin/sh\necho "$@" >> {calls}\necho Done!\n')
            (bin_dir / "sha256sum").write_text('#!/bin/sh\nexec shasum -a 256 "$@"\n')
            for tool in (sops, bin_dir / "rustdesk", bin_dir / "sha256sum"):
                tool.chmod(0o755)
            marker = root / "marker"
            script = (
                password_script(str(home))
                .replace("/etc/rustdesk/password.sha256", str(marker))
                .replace("install -d -m 700 /etc/rustdesk", f"mkdir -p {root}")
            )
            env = {"PATH": f"{bin_dir}:/usr/bin:/bin:/usr/local/bin"}

            def run():
                return subprocess.run(
                    ["sh", "-c", script], env=env, capture_output=True, text=True, check=True
                )

            self.assertIn("not in sops", run().stdout)
            self.assertFalse(calls.exists())
            Path(f"{sops}.secret").write_text("hunter2\n")
            self.assertIn("updated", run().stdout)
            self.assertEqual(calls.read_text().strip(), "--password hunter2")
            run()
            self.assertEqual(len(calls.read_text().splitlines()), 1)
            Path(f"{sops}.secret").write_text("changed\n")
            run()
            self.assertEqual(len(calls.read_text().splitlines()), 2)

    def test_script_is_valid_shell(self):
        """The script parses with sh."""
        subprocess.run(["sh", "-n", "-c", self.script], check=True)


if __name__ == "__main__":
    unittest.main()
