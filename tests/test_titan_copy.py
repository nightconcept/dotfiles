"""Run titan-copy against a local folder that stands in for Titan."""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "modules/linux/programs/titan_copy/titan-copy.sh"


class TitanCopyTest(unittest.TestCase):
    """Check that a copy is verified and that a bad copy fails."""

    def setUp(self):
        """Make a source folder, a stand-in Titan and a folder for a fake rsync."""
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.titan = self.root / "titan"
        self.bin = self.root / "bin"
        self.show = self.root / "My Show [1993]"
        for folder in (self.titan, self.bin, self.show):
            folder.mkdir()
        (self.show / "a b.mkv").write_bytes(os.urandom(300_000))

    def run_copy(self, *args):
        """Run the script with the stand-in Titan."""
        env = os.environ | {
            "TITAN_COPY_REMOTE": str(self.titan),
            "TITAN_COPY_TRIES": "2",
            "TITAN_COPY_WAIT": "0",
            "PATH": f"{self.bin}:{os.environ['PATH']}",
        }
        return subprocess.run([SCRIPT, *map(str, args)], env=env, capture_output=True, text=True)

    def fake_rsync(self, body):
        """Put a fake rsync first in PATH; $REAL is the real one."""
        fake = self.bin / "rsync"
        fake.write_text(f"#!/usr/bin/env bash\nREAL={shutil.which('rsync')}\n{body}\n")
        fake.chmod(0o755)

    def test_copies_folder_and_verifies(self):
        """A folder lands in a new destination folder with the same contents."""
        result = self.run_copy(self.show, "/mnt/titan/TVShows/")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("verified", result.stdout)
        copy = self.titan / "TVShows" / self.show.name / "a b.mkv"
        self.assertEqual(copy.read_bytes(), (self.show / "a b.mkv").read_bytes())

    def test_gap_with_same_size_and_time_fails(self):
        """A zeroed block fails the check, although size and time still match."""
        copy = self.titan / "TVShows" / "a b.mkv"
        self.fake_rsync(
            f'"$REAL" "$@"; s=$?\n[[ " $* " == *" --dry-run "* ]] && exit $s\n'
            f'dd if=/dev/zero of="{copy}" bs=4096 count=4 seek=8 conv=notrunc 2>/dev/null\n'
            f'touch -r "{self.show}/a b.mkv" "{copy}"'
        )
        result = self.run_copy(self.show / "a b.mkv", "/mnt/titan/TVShows/")
        self.assertEqual(copy.stat().st_size, 300_000)
        self.assertEqual(result.returncode, 1)
        self.assertIn("do not match", result.stderr)

    def test_retries_then_fails(self):
        """A transfer that keeps failing never reports success."""
        self.fake_rsync("exit 30")
        result = self.run_copy(self.show, "/mnt/titan/TVShows/")
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAILED after 2 tries", result.stderr)
        self.assertNotIn("verified", result.stdout)

    def test_rejects_names_smb_cannot_show(self):
        """A name that SMB clients see garbled stops the copy before it starts."""
        for name in ("a: b", "why?", "back\\slash", "dot.", "space "):
            with self.subTest(name):
                bad = self.show / name
                bad.touch()
                result = self.run_copy(self.show, "/mnt/titan/TVShows/")
                bad.unlink()
                self.assertEqual(result.returncode, 2)
                self.assertIn(name, result.stderr)
        self.assertEqual(self.run_copy(self.show, "/mnt/titan/TV: 1/").returncode, 2)
        self.assertEqual(list(self.titan.iterdir()), [])

    def test_rejects_other_destinations(self):
        """A destination outside Titan is an error, also through dot segments."""
        for dest in ("/tmp/x", "/mnt/titan/../jeanne/x", "/mnt/titan"):
            self.assertEqual(self.run_copy(self.show, dest).returncode, 2, dest)


if __name__ == "__main__":
    unittest.main()
