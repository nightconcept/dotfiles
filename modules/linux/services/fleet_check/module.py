"""Daily fleet check on terra, posted to Gotify. Runbook: docs/fleet-check.md."""

import io
import os

from pyinfra.operations import files, systemd

from modules.linux.module import HostModule

_SCRIPT_SRC = os.path.join(os.path.dirname(__file__), "fleet_check.py")
_SCRIPT_PATH = "/usr/local/bin/fleet-check"
_CONFIG_DIR = "/etc/fleet-check"
_TOKEN_PATH = f"{_CONFIG_DIR}/gotify.token"
_SERVICE_PATH = "/etc/systemd/system/fleet-check.service"
_TIMER_PATH = "/etc/systemd/system/fleet-check.timer"

# Runs as the user whose SSH keys reach the fleet. The token stays root-owned on
# disk; systemd hands it to this unit alone as a credential.
_SERVICE = """# Managed by dotfiles (modules/linux/services/fleet_check/module.py).
[Unit]
Description=Daily fleet check, posted to Gotify
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
User={user}
StateDirectory=fleet-check
LoadCredential=gotify:{token}
ExecStart=/usr/bin/python3 {script} --gotify-url {gotify_url}
TimeoutStartSec=10min
"""

_TIMER = """# Managed by dotfiles (modules/linux/services/fleet_check/module.py).
[Unit]
Description=Run the fleet check every morning

[Timer]
OnCalendar=*-*-* {time}
Persistent=true

[Install]
WantedBy=timers.target
"""


class FleetCheckModule(HostModule):
    """Install the fleet check script and its daily timer."""

    def __init__(self, user="danny", time="07:00:00", gotify_url="http://192.168.1.185:8070"):
        """Configure the fleet check.

        Args:
            user: Account whose SSH keys reach every host.
            time: Local time of day to run, as systemd OnCalendar time.
            gotify_url: Gotify server that receives the report.
        """
        self.user = user
        self.time = time
        self.gotify_url = gotify_url

    def install(self):
        """Create the root-only directory for the Gotify token."""
        files.directory(
            name=f"Ensure {_CONFIG_DIR} exists",
            path=_CONFIG_DIR,
            mode="700",
            user="root",
            group="root",
            _sudo=True,
        )

    def update(self):
        """Install the script."""
        files.put(
            name="Install the fleet check script",
            src=_SCRIPT_SRC,
            dest=_SCRIPT_PATH,
            mode="755",
            user="root",
            group="root",
            _sudo=True,
        )

    def service(self):
        """Run the check daily."""
        unit = _SERVICE.format(
            user=self.user, token=_TOKEN_PATH, script=_SCRIPT_PATH, gotify_url=self.gotify_url
        )
        files.put(
            name="Deploy fleet-check.service",
            src=io.StringIO(unit),
            dest=_SERVICE_PATH,
            mode="644",
            _sudo=True,
        )
        files.put(
            name="Deploy fleet-check.timer",
            src=io.StringIO(_TIMER.format(time=self.time)),
            dest=_TIMER_PATH,
            mode="644",
            _sudo=True,
        )
        systemd.service(
            name="Enable fleet-check.timer",
            service="fleet-check.timer",
            running=True,
            enabled=True,
            daemon_reload=True,
            _sudo=True,
        )

    def remove(self):
        """Disable the timer and remove the script. The token is kept."""
        systemd.service(
            name="Disable fleet-check.timer",
            service="fleet-check.timer",
            running=False,
            enabled=False,
            _sudo=True,
        )
        for path in (_TIMER_PATH, _SERVICE_PATH, _SCRIPT_PATH):
            files.file(name=f"Remove {path}", path=path, present=False, _sudo=True)
