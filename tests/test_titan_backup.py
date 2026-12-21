"""Run the titan-backup scripts against fake ssh, rsync, mountpoint and restic."""

import os
import shutil
import stat
import subprocess
import tempfile
import textwrap
import unittest
from pathlib import Path

MODULE = Path(__file__).resolve().parents[1] / "modules/linux/programs/titan_backup"
MIRROR = MODULE / "titan-backup.sh"
RESTIC = MODULE / "titan-backup-restic.sh"


def _write_tool(directory, name, body):
    """Write an executable shell stub into the fake PATH directory."""
    path = directory / name
    path.write_text("#!/usr/bin/env bash\n" + textwrap.dedent(body))
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


class MirrorScriptTest(unittest.TestCase):
    """Check that one missing folder is skipped and the run still fails at the end."""

    def setUp(self):
        """Fake mog's tree locally; ssh runs its command here and rsync logs calls."""
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.src = root / "export/titan"
        self.dst = root / "jeanne/titan-backup"
        self.bin = root / "bin"
        self.bin.mkdir()
        self.log = root / "rsync.log"
        _write_tool(self.bin, "mountpoint", "exit 0\n")
        # ssh HOST CMD: drop the options and host, then run CMD locally.
        _write_tool(
            self.bin,
            "ssh",
            """\
            while [[ $1 == -o ]]; do shift 2; done
            shift
            eval "${*//mountpoint -q/true}"
            """,
        )
        _write_tool(self.bin, "rsync", 'printf "%s\\n" "$*" >> "$RSYNC_LOG"\n')

    def run_mirror(self, folders):
        """Create the given source folders and run the mirror script."""
        for folder in folders:
            (self.src / folder).mkdir(parents=True, exist_ok=True)
        env = dict(
            os.environ,
            PATH=f"{self.bin}:{os.environ['PATH']}",
            RSYNC_LOG=str(self.log),
            TITAN_BACKUP_SRC=str(self.src),
            TITAN_BACKUP_DST=str(self.dst),
        )
        return subprocess.run(
            ["bash", str(MIRROR)], env=env, capture_output=True, text=True, check=False
        )

    def rsync_folders(self):
        """Return the source folder of each rsync call, in order."""
        if not self.log.exists():
            return []
        calls = self.log.read_text().splitlines()
        return [line.split()[-2].rstrip("/").rsplit("/", 1)[-1] for line in calls]

    def test_all_present_succeeds(self):
        """Every folder is mirrored and the script exits 0."""
        folders = "Backups Personal Photos Books Music Audiobooks Comics Software data vesper "
        folders += "Podcasts Sports aurral"
        result = self.run_mirror(folders.split())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.rsync_folders(), folders.split())
        self.assertIn("--exclude=/immich/", self.log.read_text().splitlines()[2])
        self.assertNotIn("/immich/", self.log.read_text().splitlines()[0])

    def test_missing_folder_is_skipped(self):
        """A missing folder is logged, later folders still run, and the exit is non-zero."""
        present = "Backups Personal Books Music Audiobooks Comics Software data vesper "
        present += "Podcasts Sports aurral"
        result = self.run_mirror(present.split())
        self.assertEqual(result.returncode, 1)
        self.assertIn("SKIP Photos", result.stderr)
        self.assertIn("missing: Photos", result.stderr)
        self.assertEqual(self.rsync_folders(), present.split())

    def test_unmounted_pool_stops_before_rsync(self):
        """Without Titan's Backups folder nothing is mirrored."""
        result = self.run_mirror([])
        self.assertEqual(result.returncode, 1)
        self.assertIn("not mounted", result.stderr)
        self.assertEqual(self.rsync_folders(), [])


class ResticScriptTest(unittest.TestCase):
    """Check the restic steps against a real throwaway repository."""

    def setUp(self):
        """Create a mirror with a few files, a password file and an empty repo path."""
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.mirror = root / "titan-backup"
        for index in range(6):
            folder = self.mirror / f"Folder{index % 2}"
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"file{index}.txt").write_text(f"content {index}\n" * (index + 1))
        (self.mirror / ".deleted/2026-12-20").mkdir(parents=True)
        (self.mirror / ".deleted/2026-12-20/old.txt").write_text("old")
        self.password = root / "restic-password"
        self.password.write_text("test-password\n")
        self.password.chmod(0o600)
        self.env = dict(
            os.environ,
            RESTIC_REPOSITORY=str(root / "repo"),
            RESTIC_PASSWORD_FILE=str(self.password),
            RESTIC_CACHE_DIR=str(root / "cache"),
            TITAN_BACKUP_DST=str(self.mirror),
            TITAN_BACKUP_RESTORE_FILES="3",
            TITAN_BACKUP_RESTORE_PARENT=str(root),
        )
        self.root = root

    def run_restic_script(self, *args, **env):
        """Run titan-backup-restic with extra environment variables."""
        return subprocess.run(
            ["bash", str(RESTIC), *args],
            env=dict(self.env, **env),
            capture_output=True,
            text=True,
            check=False,
        )

    def test_missing_password_file_is_clear(self):
        """Without the password file every step stops and names the file."""
        self.password.unlink()
        for step in ("backup", "forget", "check", "restore-test", "stale-check"):
            result = self.run_restic_script(step)
            self.assertEqual(result.returncode, 1, step)
            self.assertIn("password file", result.stderr)
            self.assertIn(str(self.password), result.stderr)

    def test_open_password_file_is_refused(self):
        """A password file readable by others is refused."""
        self.password.chmod(0o644)
        result = self.run_restic_script("backup")
        self.assertEqual(result.returncode, 1)
        self.assertIn("chmod 600", result.stderr)

    @unittest.skipUnless(shutil.which("restic"), "restic is not installed")
    def test_missing_repository_is_not_created(self):
        """The script never runs restic init."""
        result = self.run_restic_script("backup")
        self.assertEqual(result.returncode, 1)
        self.assertIn("restic init", result.stderr)
        self.assertFalse((self.root / "repo").exists())

    @unittest.skipUnless(shutil.which("restic"), "restic is not installed")
    def test_backup_restore_prune_and_staleness(self):
        """Snapshot, restore-test, stale-check, forget and check all pass, and fail when due."""
        subprocess.run(["restic", "init"], env=self.env, check=True, capture_output=True)
        for step in ("backup", "stale-check", "restore-test", "forget", "check"):
            result = self.run_restic_script(step)
            self.assertEqual(result.returncode, 0, f"{step}: {result.stderr}")

        listing = subprocess.run(
            ["restic", "ls", "latest"], env=self.env, check=True, capture_output=True, text=True
        ).stdout
        self.assertNotIn(".deleted", listing)
        self.assertEqual(list(self.root.glob("titan-restore-test.*")), [])

        stale = self.run_restic_script("stale-check", TITAN_BACKUP_STALE_HOURS="0")
        self.assertEqual(stale.returncode, 1)
        self.assertIn("over the 0 h limit", stale.stderr)

        # Same size and mtime but different bytes: the restore test must catch it.
        for path in self.mirror.glob("Folder*/*.txt"):
            info = path.stat()
            path.write_text("X" * info.st_size)
            os.utime(path, ns=(info.st_atime_ns, info.st_mtime_ns))
        broken = self.run_restic_script("restore-test")
        self.assertEqual(broken.returncode, 1)
        self.assertIn("FAIL sha256", broken.stderr)
        self.assertEqual(list(self.root.glob("titan-restore-test.*")), [])


class ModuleUnitsTest(unittest.TestCase):
    """Check the rendered systemd units without running pyinfra."""

    def setUp(self):
        """Import the module; skip when pyinfra is not importable."""
        try:
            from modules.linux.programs.titan_backup.module import TitanBackupModule
        except ImportError as error:  # pragma: no cover
            self.skipTest(f"pyinfra not importable: {error}")
        self.module = TitanBackupModule(repository="rest:http://example.invalid/titan")
        self.units = self.module.units()

    def test_every_service_alerts_and_runs_idle(self):
        """Each backup service alerts on failure and runs as the user at idle I/O."""
        for name, content in self.units.items():
            if not name.endswith(".service") or name.startswith("titan-backup-alert@"):
                continue
            self.assertIn("OnFailure=titan-backup-alert@%N.service", content, name)
            self.assertIn("IOSchedulingClass=idle", content, name)
            self.assertIn("User=danny", content, name)
            self.assertIn("RESTIC_REPOSITORY=rest:http://example.invalid/titan", content, name)
            self.assertNotIn(" init", content, name)

    def test_daily_timer_snapshots_after_mirror(self):
        """The daily timer starts the snapshot, which pulls in the mirror first."""
        self.assertIn("OnCalendar=*-*-* 05:15:00", self.units["titan-backup.timer"])
        self.assertIn("Unit=titan-backup-snapshot.service", self.units["titan-backup.timer"])
        snapshot = self.units["titan-backup-snapshot.service"]
        self.assertIn("Wants=titan-backup.service", snapshot)
        self.assertIn("After=titan-backup.service", snapshot)
        self.assertNotIn("Requires=titan-backup.service", snapshot)
        self.assertEqual(len(self.module.timers()), 4)


if __name__ == "__main__":
    unittest.main()
