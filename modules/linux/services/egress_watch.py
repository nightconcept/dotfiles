"""Per-container outbound destination watch for pyinfra Docker hosts.

The same watch as the NixOS module `modules/nixos/services/egress-watch`: Falco (modern
eBPF probe, container plugin) loads only the egress rule, and egress_baseline.py learns
or enforces (image, destination) pairs. Falco comes from Falco's apt repository; its
packaged units stay masked, and Falco runs as `egress-watch-falco.service` with this
module's configuration. Runbook: docs/security.md#egress-watch.
"""

import io
import json
from pathlib import Path

from pyinfra.operations import apt, files, server, systemd
from pyinfra.operations.util import any_changed

from modules.linux.module import HostModule

REPO = Path(__file__).resolve().parents[3]
SOURCE = REPO / "modules/nixos/services/egress-watch"
LIB_DIR = "/usr/local/lib/egress-watch"
ETC_DIR = "/etc/egress-watch"
FALCO_LOG = "/var/log/falco/egress.json"
TOKEN_FILE = f"{ETC_DIR}/gotify.token"
KEYRING = "/etc/apt/keyrings/falco.asc"
# Units from the falco package. Masked so the package never starts a second Falco
# (with the stock rules) or updates rules at runtime.
PACKAGE_UNITS = [
    "falco-modern-bpf.service",
    "falco-bpf.service",
    "falco-kmod.service",
    "falco-kmod-inject.service",
    "falco-custom.service",
    "falcoctl-artifact-follow.service",
]

HARDENING = """\
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ProtectKernelModules=true
ProtectClock=true
ProtectControlGroups=true
RestrictRealtime=true
RestrictSUIDSGID=true
LockPersonality=true
"""

FALCO_UNIT = (
    """\
[Unit]
Description=Falco for egress-watch (outbound connects from containers)
Documentation=https://falco.org/docs/
After=docker.service

[Service]
ExecStartPre=/usr/bin/falco -c {etc}/falco.yaml -V {lib}/falco_egress_rules.yaml
ExecStart=/usr/bin/falco -c {etc}/falco.yaml
Restart=on-failure
LogsDirectory=falco
CapabilityBoundingSet=CAP_BPF CAP_PERFMON CAP_SYS_PTRACE CAP_SYS_RESOURCE
MemoryHigh=384M
MemoryMax=512M
CPUQuota=50%
CPUWeight=50
TasksMax=64
"""
    + HARDENING
    + """
[Install]
WantedBy=multi-user.target
"""
)

WATCH_UNIT = (
    """\
[Unit]
Description=Per-container outbound destination watch ({mode})
After=egress-watch-falco.service network-online.target
Wants=egress-watch-falco.service network-online.target

[Service]
ExecStart=/usr/bin/python3 -u {lib}/egress_baseline.py run {etc}/config.json
Restart=on-failure
RestartSec=10s
StateDirectory=egress-watch
StateDirectoryMode=0700
LogsDirectory=egress-watch
LogsDirectoryMode=0755
UMask=0022
ReadWritePaths=-/var/log/falco
MemoryHigh=192M
MemoryMax=256M
CPUQuota=25%
Nice=10
TasksMax=16
CapabilityBoundingSet=
PrivateDevices=true
ProtectKernelTunables=true
ProtectHostname=true
RestrictNamespaces=true
SystemCallArchitectures=native
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
"""
    + HARDENING
    + """
[Install]
WantedBy=multi-user.target
"""
)

EXPORT_COMMAND = """\
#!/bin/sh
# Print learned (image, destination) pairs as TOML for the host's egress allowlist.
exec /usr/bin/python3 {lib}/egress_baseline.py export {etc}/config.json "$@"
"""


class EgressWatchModule(HostModule):
    """Install Falco from its apt repository and run the egress baseline watch."""

    def __init__(
        self,
        host: str,
        mode: str = "learn",
        gotify_url: str = "http://192.168.1.185:8070",
    ):
        """Set the host name, mode and Gotify server.

        Args:
            host: Host name in reports; its allowlist is
                hosts/linux/<host>/egress-allowlist.toml, if that file exists.
            mode: "learn" records new pairs; "enforce" reports pairs outside the
                allowlist. Enforce reads the Gotify token from /etc/egress-watch/gotify.token
                (created by hand, mode 600); without it, reports go to the events file only.
            gotify_url: Gotify server for enforce-mode reports.
        """
        if mode not in {"learn", "enforce"}:
            raise ValueError("mode must be learn or enforce")
        self.host = host
        self.mode = mode
        self.gotify_url = gotify_url
        self.host_allowlist = REPO / "hosts/linux" / host / "egress-allowlist.toml"

    def allowlists(self):
        """Allowlist paths on the host, in load order."""
        paths = [f"{LIB_DIR}/allowlist-common.toml"]
        if self.host_allowlist.exists():
            paths.append(f"{ETC_DIR}/allowlist.toml")
        return paths

    def config(self):
        """Settings for egress_baseline.py, as the NixOS module writes them."""
        return {
            "mode": self.mode,
            "hostname": self.host,
            "falcoLog": FALCO_LOG,
            "stateFile": "/var/lib/egress-watch/state.json",
            "eventsFile": "/var/log/egress-watch/events.json",
            "allowlists": self.allowlists(),
            "gotifyUrl": self.gotify_url,
            "gotifyTokenFile": TOKEN_FILE if self.mode == "enforce" else None,
        }

    @staticmethod
    def falco_config():
        """falco.yaml (JSON is YAML) matching the NixOS module's settings."""
        return {
            "engine": {"kind": "modern_ebpf"},
            "rules_files": [f"{LIB_DIR}/falco_egress_rules.yaml"],
            "load_plugins": ["container"],
            "plugins": [
                {
                    "name": "container",
                    "library_path": "/usr/share/falco/plugins/libcontainer.so",
                    "init_config": {"label_max_len": 100, "with_size": False},
                }
            ],
            "priority": "notice",
            "json_output": True,
            "json_include_output_property": False,
            "json_include_tags_property": True,
            "stdout_output": {"enabled": False},
            "syslog_output": {"enabled": False},
            "file_output": {"enabled": True, "keep_alive": True, "filename": FALCO_LOG},
            "log_stderr": True,
            "log_syslog": False,
            "watch_config_files": False,
            "webserver": {"enabled": False, "listen_address": "127.0.0.1"},
            "metrics": {"interval": "1h"},
        }

    def units(self):
        """Every systemd unit this module installs, keyed by file name."""
        return {
            "egress-watch-falco.service": FALCO_UNIT.format(etc=ETC_DIR, lib=LIB_DIR),
            "egress-watch.service": WATCH_UNIT.format(etc=ETC_DIR, lib=LIB_DIR, mode=self.mode),
        }

    def install(self):
        """Add Falco's apt repository and install Falco without its driver dialog."""
        files.directory(path="/etc/apt/keyrings", mode="755", _sudo=True)
        files.download(
            name="Install Falco repository signing key",
            src="https://falco.org/repo/falcosecurity-packages.asc",
            dest=KEYRING,
            mode="644",
            _sudo=True,
        )
        files.put(
            name="Configure Falco apt repository",
            src=io.StringIO(
                f"deb [signed-by={KEYRING}] https://download.falco.org/packages/deb stable main\n"
            ),
            dest="/etc/apt/sources.list.d/falcosecurity.list",
            mode="644",
            _sudo=True,
        )
        # Mask first, so the package's postinst cannot start a Falco of its own.
        server.shell(
            name="Mask the falco package's own units",
            commands=[f"systemctl mask {' '.join(PACKAGE_UNITS)}"],
            _sudo=True,
        )
        apt.update(name="Update apt for Falco", _sudo=True)
        server.shell(
            name="Install Falco (no driver dialog, no falcoctl)",
            commands=[
                "dpkg -s falco >/dev/null 2>&1 || "
                "DEBIAN_FRONTEND=noninteractive FALCO_FRONTEND=noninteractive "
                "FALCO_DRIVER_CHOICE=none FALCOCTL_ENABLED=no apt-get install -y falco"
            ],
            _sudo=True,
        )

    def update(self):
        """Install the script, rules, allowlists and configuration."""
        files.directory(
            name="Create egress-watch lib directory", path=LIB_DIR, mode="755", _sudo=True
        )
        files.directory(
            name="Create egress-watch etc directory", path=ETC_DIR, mode="755", _sudo=True
        )
        self._watch_changes = []
        self._falco_changes = []
        for name in ["egress_baseline.py", "allowlist-common.toml", "falco_egress_rules.yaml"]:
            op = files.put(
                name=f"Install {LIB_DIR}/{name}",
                src=str(SOURCE / name),
                dest=f"{LIB_DIR}/{name}",
                mode="644",
                _sudo=True,
            )
            (self._falco_changes if name.endswith(".yaml") else self._watch_changes).append(op)
        if self.host_allowlist.exists():
            self._watch_changes.append(
                files.put(
                    name="Install the host egress allowlist",
                    src=str(self.host_allowlist),
                    dest=f"{ETC_DIR}/allowlist.toml",
                    mode="644",
                    _sudo=True,
                )
            )
        self._watch_changes.append(
            files.put(
                name="Install egress-watch config.json",
                src=io.StringIO(json.dumps(self.config(), indent=2) + "\n"),
                dest=f"{ETC_DIR}/config.json",
                mode="644",
                _sudo=True,
            )
        )
        self._falco_changes.append(
            files.put(
                name="Install egress-watch falco.yaml",
                src=io.StringIO(json.dumps(self.falco_config(), indent=2) + "\n"),
                dest=f"{ETC_DIR}/falco.yaml",
                mode="644",
                _sudo=True,
            )
        )
        files.put(
            name="Install egress-watch-export",
            src=io.StringIO(EXPORT_COMMAND.format(etc=ETC_DIR, lib=LIB_DIR)),
            dest="/usr/local/bin/egress-watch-export",
            mode="755",
            _sudo=True,
        )

    def service(self):
        """Install, enable and (on change) restart Falco and the watch."""
        for name, content in self.units().items():
            op = files.put(
                name=f"Install {name}",
                src=io.StringIO(content),
                dest=f"/etc/systemd/system/{name}",
                mode="644",
                _sudo=True,
            )
            (self._falco_changes if "falco" in name else self._watch_changes).append(op)
        systemd.daemon_reload(name="Reload systemd for egress-watch", _sudo=True)
        for unit, changes in [
            ("egress-watch-falco.service", self._falco_changes),
            ("egress-watch.service", self._watch_changes),
        ]:
            systemd.service(
                name=f"Enable and start {unit}",
                service=unit,
                running=True,
                enabled=True,
                _sudo=True,
            )
            systemd.service(
                name=f"Restart {unit} after a change",
                service=unit,
                restarted=True,
                _if=any_changed(*changes),
                _sudo=True,
            )

    def remove(self):
        """Stop and remove the watch and Falco; keeps /var/lib/egress-watch."""
        for unit in self.units():
            systemd.service(
                name=f"Stop {unit}", service=unit, running=False, enabled=False, _sudo=True
            )
            files.file(
                name=f"Remove {unit}", path=f"/etc/systemd/system/{unit}", present=False, _sudo=True
            )
        apt.packages(name="Remove Falco", packages=["falco"], present=False, _sudo=True)
        files.directory(name=f"Remove {LIB_DIR}", path=LIB_DIR, present=False, _sudo=True)
        # Keeps the hand-made Gotify token in /etc/egress-watch.
        for name in ["falco.yaml", "config.json", "allowlist.toml"]:
            files.file(
                name=f"Remove {ETC_DIR}/{name}", path=f"{ETC_DIR}/{name}", present=False, _sudo=True
            )
        files.file(
            name="Remove egress-watch-export",
            path="/usr/local/bin/egress-watch-export",
            present=False,
            _sudo=True,
        )
