"""Grafana Alloy log agent for Debian and Ubuntu hosts.

Ships journald, and optionally Docker json-file logs, to the central Loki on
Vincent. The component fragments live in shared/alloy and are the same ones
the NixOS module (modules/nixos/services/logging/alloy.nix) uses, so every
host gets the same labels. Runbook: docs/logging.md.
"""

import io
from pathlib import Path

from pyinfra.operations import apt, files, server, systemd
from pyinfra.operations.util import any_changed

from modules.linux.module import HostModule

FRAGMENTS = Path(__file__).resolve().parents[3] / "shared" / "alloy"
DEFAULT_LOKI_URL = "http://192.168.1.185:3100"
LISTEN_ADDRESS = "127.0.0.1:12345"
KEYRING = "/etc/apt/keyrings/grafana.asc"
SOURCES = "/etc/apt/sources.list.d/grafana.list"


def render_config(loki_url: str = DEFAULT_LOKI_URL, docker: bool = False) -> str:
    """Return the Alloy configuration for one host.

    Args:
        loki_url: Base URL of the central Loki, without the push path.
        docker: Also read Docker container logs through the Docker API. Use it
            on hosts whose Docker logging driver is json-file; with the
            journald driver the journal already holds them.

    Returns:
        The text of a single config.alloy file.
    """
    parts = [
        "// Managed by dotfiles (modules/linux/services/alloy.py). Local edits are replaced.\n",
        'loki.write "central" {\n'
        "\tendpoint {\n"
        f'\t\turl = "{loki_url.rstrip("/")}/loki/api/v1/push"\n'
        "\t}\n"
        "}\n",
        (FRAGMENTS / "journal.alloy").read_text(),
    ]
    if docker:
        parts.append((FRAGMENTS / "docker.alloy").read_text())
    return "\n".join(parts)


def render_defaults() -> str:
    """Return /etc/default/alloy, read by the packaged systemd unit."""
    return (
        "# Managed by dotfiles (modules/linux/services/alloy.py).\n"
        'CONFIG_FILE="/etc/alloy/config.alloy"\n'
        f'CUSTOM_ARGS="--server.http.listen-addr={LISTEN_ADDRESS} --disable-reporting"\n'
        "RESTART_ON_UPGRADE=true\n"
    )


class AlloyModule(HostModule):
    """Installs Alloy from Grafana's apt repository and ships logs to Loki."""

    def __init__(self, loki_url: str = DEFAULT_LOKI_URL, docker: bool = False):
        """Initialize the Alloy module.

        Args:
            loki_url: Base URL of the central Loki.
            docker: Read Docker json-file container logs as well as journald.
        """
        self.loki_url = loki_url
        self.docker = docker
        self._changes = []

    def install(self):
        """Add Grafana's apt repository and install Alloy."""
        apt.packages(
            name="Install Alloy repository prerequisites",
            packages=["ca-certificates", "curl"],
            _sudo=True,
        )
        files.directory(path="/etc/apt/keyrings", mode="755", _sudo=True)
        files.download(
            name="Install Grafana repository signing key",
            src="https://apt.grafana.com/gpg.key",
            dest=KEYRING,
            mode="644",
            _sudo=True,
        )
        files.put(
            name="Configure Grafana apt repository",
            src=io.StringIO(f"deb [signed-by={KEYRING}] https://apt.grafana.com stable main\n"),
            dest=SOURCES,
            mode="644",
            _sudo=True,
        )
        apt.packages(
            name="Install Alloy",
            packages=["alloy"],
            update=True,
            _sudo=True,
        )

    def update(self):
        """Write the configuration and give the agent read access to its sources."""
        groups = ["adm", "systemd-journal"] + (["docker"] if self.docker else [])
        server.shell(
            name="Add the alloy user to its log groups",
            commands=[f"usermod -aG {','.join(groups)} alloy"],
            _sudo=True,
        )
        config = files.put(
            name="Deploy Alloy configuration",
            src=io.StringIO(render_config(self.loki_url, self.docker)),
            dest="/etc/alloy/config.alloy",
            user="root",
            group="alloy",
            mode="640",
            _sudo=True,
        )
        defaults = files.put(
            name="Deploy Alloy service settings",
            src=io.StringIO(render_defaults()),
            dest="/etc/default/alloy",
            mode="644",
            _sudo=True,
        )
        self._changes = [config, defaults]

    def service(self):
        """Enable Alloy and restart it when its configuration changed."""
        systemd.service(
            name="Enable and start Alloy",
            service="alloy",
            running=True,
            enabled=True,
            _sudo=True,
        )
        if self._changes:
            systemd.service(
                name="Restart Alloy after a configuration change",
                service="alloy",
                restarted=True,
                _if=any_changed(*self._changes),
                _sudo=True,
            )

    def remove(self):
        """Stop and purge Alloy and its repository."""
        systemd.service(
            name="Stop Alloy",
            service="alloy",
            running=False,
            enabled=False,
            _sudo=True,
        )
        apt.packages(name="Purge Alloy", packages=["alloy"], present=False, _sudo=True)
        files.file(name="Remove Grafana apt repository", path=SOURCES, present=False, _sudo=True)
        files.file(name="Remove Grafana signing key", path=KEYRING, present=False, _sudo=True)
