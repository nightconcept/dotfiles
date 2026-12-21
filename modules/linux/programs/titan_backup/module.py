"""Daily backup of Titan's essential folders from mog to Terra's Jeanne array.

Two layers: an rsync mirror in /mnt/jeanne/titan-backup, then restic snapshots of that
mirror in a repository on Jeanne. Docs: docs/backups.md.
"""

import io
import os

from pyinfra.operations import apt, files, systemd

from modules.linux.module import HostModule

_SCRIPT_DEST = "/usr/local/bin/titan-backup"
_RESTIC_SCRIPT_DEST = "/usr/local/bin/titan-backup-restic"
_TOKEN_DIR = "/etc/titan-backup"
_TOKEN_PATH = f"{_TOKEN_DIR}/gotify.token"
_UNIT_DIR = "/etc/systemd/system"

# Replaced by the titan-backup-alert@.service template.
_OBSOLETE_UNITS = ("titan-backup-alert.service",)

# Shared by every service: run as the user, at idle I/O priority, only with Jeanne
# mounted, and alert through Gotify on failure (%N is the failing unit's name).
_SERVICE_HEAD = """\
[Unit]
Description={description}
RequiresMountsFor=/mnt/jeanne
OnFailure=titan-backup-alert@%N.service
{extra_unit}
[Service]
Type=oneshot
User={user}
Group={user}
Nice=10
IOSchedulingClass=idle
Environment="RESTIC_REPOSITORY={repository}"
Environment="RESTIC_PASSWORD_FILE={password_file}"
"""

_TIMER_UNIT = """\
[Unit]
Description={description}

[Timer]
OnCalendar={on_calendar}
Persistent=true
Unit={unit}

[Install]
WantedBy=timers.target
"""

# The token stays in a root-only file and goes in a header, so it never reaches logs.
_ALERT_UNIT = """\
[Unit]
Description=Alert through Gotify when %i fails

[Service]
Type=oneshot
ExecStart=/bin/sh -c 'test -r {token} || exit 0; \
curl --fail --silent --show-error -o /dev/null -H "X-Gotify-Key: $(cat {token})" \
-F title="%i failed on terra" \
-F message="Run: journalctl -u %i" -F priority=8 {gotify_url}/message'
"""


class TitanBackupModule(HostModule):
    """Install the titan-backup mirror, its restic snapshots, timers and alerts.

    The restic password is read from a local file that Danny creates by hand.
    TODO: once this works, move the password to sops in dotfiles.
    """

    def __init__(
        self,
        user="danny",
        on_calendar="*-*-* 05:15:00",
        prune_on_calendar="Sun *-*-* 07:00:00",
        restore_test_on_calendar="*-*-01 08:00:00",
        stale_check_on_calendar="*-*-* 12:00:00",
        repository="/mnt/jeanne/restic/titan",
        password_file="/home/danny/.config/titan-backup/restic-password",
        gotify_url="http://192.168.1.185:8070",
    ):
        """Set the run user, schedules, restic repository and Gotify server.

        Args:
            user: Account that owns the SSH key for mog and writes to Jeanne.
            on_calendar: When to mirror and then snapshot. Daily 05:15 runs after mog's
                SnapRAID sync (02:30 to 02:55) and outside rotom's 23:00-04:00 GPU window.
            prune_on_calendar: When to forget and prune old snapshots, then check 5 %
                of the repository's data.
            restore_test_on_calendar: When to restore random files and compare them.
            stale_check_on_calendar: When to alert if the newest snapshot is over 36 h old.
            repository: Restic repository. The only place it is set; a rest-server
                would be a `rest:` URL here.
            password_file: Restic password file (mode 600), created by hand.
            gotify_url: Gotify server that receives failure alerts.
        """
        self.user = user
        self.on_calendar = on_calendar
        self.prune_on_calendar = prune_on_calendar
        self.restore_test_on_calendar = restore_test_on_calendar
        self.stale_check_on_calendar = stale_check_on_calendar
        self.repository = repository
        self.password_file = password_file
        self.gotify_url = gotify_url
        here = os.path.dirname(__file__)
        self.local_script = os.path.join(here, "titan-backup.sh")
        self.local_restic_script = os.path.join(here, "titan-backup-restic.sh")

    def _service(self, description, exec_lines, extra_unit=""):
        """Render a oneshot service with the shared head and the given ExecStart lines."""
        head = _SERVICE_HEAD.format(
            description=description,
            extra_unit=extra_unit,
            user=self.user,
            repository=self.repository,
            password_file=self.password_file,
        )
        return head + "".join(f"ExecStart={line}\n" for line in exec_lines)

    def units(self):
        """Return every systemd unit this module installs, keyed by file name."""
        restic = _RESTIC_SCRIPT_DEST
        after_snapshot = "After=titan-backup-snapshot.service\n"
        return {
            "titan-backup.service": self._service(
                "Mirror Titan's essential folders from mog to Jeanne",
                [_SCRIPT_DEST],
                "After=network-online.target\nWants=network-online.target\n",
            ),
            # Wants, not Requires: a folder that failed to mirror must not stop the
            # snapshot of the others. titan-backup.service alerts on its own.
            "titan-backup-snapshot.service": self._service(
                "Snapshot the Titan mirror with restic",
                [f"{restic} backup"],
                "Wants=titan-backup.service\nAfter=titan-backup.service\n",
            ),
            "titan-backup.timer": _TIMER_UNIT.format(
                description="Mirror Titan and snapshot it daily",
                on_calendar=self.on_calendar,
                unit="titan-backup-snapshot.service",
            ),
            "titan-backup-prune.service": self._service(
                "Forget and prune old Titan snapshots, then check the repository",
                [f"{restic} forget", f"{restic} check"],
                after_snapshot,
            ),
            "titan-backup-prune.timer": _TIMER_UNIT.format(
                description="Prune and check the Titan restic repository weekly",
                on_calendar=self.prune_on_calendar,
                unit="titan-backup-prune.service",
            ),
            "titan-backup-restore-test.service": self._service(
                "Restore random files from the latest Titan snapshot and compare them",
                [f"{restic} restore-test"],
                "After=titan-backup-snapshot.service titan-backup-prune.service\n",
            ),
            "titan-backup-restore-test.timer": _TIMER_UNIT.format(
                description="Test a Titan restore monthly",
                on_calendar=self.restore_test_on_calendar,
                unit="titan-backup-restore-test.service",
            ),
            "titan-backup-stale.service": self._service(
                "Alert if the newest Titan snapshot is over 36 hours old",
                [f"{restic} stale-check"],
                after_snapshot,
            ),
            "titan-backup-stale.timer": _TIMER_UNIT.format(
                description="Check daily that Titan snapshots are fresh",
                on_calendar=self.stale_check_on_calendar,
                unit="titan-backup-stale.service",
            ),
            "titan-backup-alert@.service": _ALERT_UNIT.format(
                token=_TOKEN_PATH, gotify_url=self.gotify_url
            ),
        }

    def timers(self):
        """Return the names of the timers to enable."""
        return [name for name in self.units() if name.endswith(".timer")]

    def install(self):
        """Install restic, the scripts, and the token and password directories."""
        apt.packages(
            name="Install restic and jq for titan-backup",
            packages=["restic", "jq"],
            _sudo=True,
        )
        for src, dest in (
            (self.local_script, _SCRIPT_DEST),
            (self.local_restic_script, _RESTIC_SCRIPT_DEST),
        ):
            files.put(
                name=f"Install {dest}",
                src=src,
                dest=dest,
                mode="755",
                _sudo=True,
            )
        files.directory(
            name="Ensure the titan-backup token directory exists",
            path=_TOKEN_DIR,
            mode="700",
            _sudo=True,
        )
        # The password file itself is created by hand (docs/backups.md).
        files.directory(
            name="Ensure the titan-backup password directory exists",
            path=os.path.dirname(self.password_file),
            user=self.user,
            group=self.user,
            mode="700",
            _sudo=True,
        )

    def update(self):
        """Nothing to update; install() replaces the scripts."""

    def service(self):
        """Install the units, drop obsolete ones, and enable the timers."""
        for name in _OBSOLETE_UNITS:
            files.file(
                name=f"Remove obsolete {name}",
                path=f"{_UNIT_DIR}/{name}",
                present=False,
                _sudo=True,
            )
        for name, content in self.units().items():
            files.put(
                name=f"Install {name}",
                src=io.StringIO(content),
                dest=f"{_UNIT_DIR}/{name}",
                mode="644",
                _sudo=True,
            )
        systemd.daemon_reload(name="Reload systemd for titan-backup", _sudo=True)
        for timer in self.timers():
            systemd.service(
                name=f"Enable {timer}",
                service=timer,
                running=True,
                enabled=True,
                _sudo=True,
            )

    def remove(self):
        """Disable the timers and remove the units and scripts. Keeps the backup data."""
        for timer in self.timers():
            systemd.service(
                name=f"Disable {timer}",
                service=timer,
                running=False,
                enabled=False,
                _sudo=True,
            )
        paths = [f"{_UNIT_DIR}/{name}" for name in (*self.units(), *_OBSOLETE_UNITS)]
        for path in (*paths, _SCRIPT_DEST, _RESTIC_SCRIPT_DEST):
            files.file(name=f"Remove {path}", path=path, present=False, _sudo=True)
