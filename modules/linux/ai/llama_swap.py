"""llama-swap module for terra's local LLM routing."""

import io
import os

from pyinfra.operations import files, server, systemd

from modules.linux.ai.catalog import RADIANCE_CONTAINER, render_llama_swap_config
from modules.linux.ai.scheduler import gpu_window_open
from modules.linux.ai.versions import VERSIONS
from modules.linux.module import HostModule

_POLKIT_RULE = """\
// Managed by dotfiles (llama-swap module).
// Lets {user} start and stop llama-swap.service only. Other units and verbs stay denied.
polkit.addRule(function(action, subject) {{
    if (action.id == "org.freedesktop.systemd1.manage-units" &&
        subject.user == "{user}" &&
        action.lookup("unit") == "llama-swap.service" &&
        (action.lookup("verb") == "start" || action.lookup("verb") == "stop")) {{
        return polkit.Result.YES;
    }}
}});
"""

_SERVICE_UNIT = """\
[Unit]
Description=llama-swap model router
After=network.target
RequiresMountsFor=/mnt/storage/llm-models

[Service]
Type=simple
User={user}
Environment=ROCM_PATH=/opt/rocm
Environment=LD_LIBRARY_PATH={lib_path}
ExecStart=/opt/llama-swap/llama-swap --config /etc/llama-swap/config.yaml --listen {listen}
# Radiance runs in Docker outside this unit's cgroup; never leave it holding the card.
ExecStopPost=-/usr/bin/docker rm -f {radiance_container}
Restart=on-failure
RestartSec=5

[Install]
WantedBy=multi-user.target
"""


class LlamaSwapModule(HostModule):
    """Manages llama-swap installation and service lifecycle."""

    def __init__(self):
        """Initialize llama-swap paths and version."""
        self.user = os.environ.get("USER", "danny")
        self.install_dir = "/opt/llama-swap"
        self.version = VERSIONS["llama_swap"]["version"]
        self.config_dir = "/etc/llama-swap"
        self.config_path = f"{self.config_dir}/config.yaml"
        self.listen = os.environ.get("LLAMA_SWAP_LISTEN", "0.0.0.0:8080")

    def install(self):
        """Ensure target directories exist."""
        server.shell(
            name=f"Ensure {self.install_dir} and {self.config_dir} exist",
            commands=[f"mkdir -p {self.install_dir} {self.config_dir}"],
            _sudo=True,
        )

    def update(self):
        """Install or update llama-swap from GitHub releases."""
        server.shell(
            name="Install llama-swap binary",
            commands=[
                f"""
                set -eu

                VERSION="{self.version}"
                VERSION_FILE="{self.install_dir}/VERSION"

                if [ -f "$VERSION_FILE" ] \
                    && [ "$(cat "$VERSION_FILE")" = "$VERSION" ] \
                    && [ -x "{self.install_dir}/llama-swap" ]; then
                    exit 0
                fi

                ARCH="$(uname -m)"
                case "$ARCH" in
                    x86_64|amd64)
                        ASSET_ARCH="amd64"
                        SHA256="{VERSIONS["llama_swap"]["sha256_amd64"]}"
                        ;;
                    aarch64|arm64)
                        ASSET_ARCH="arm64"
                        SHA256="{VERSIONS["llama_swap"]["sha256_arm64"]}"
                        ;;
                    *)
                        echo "unsupported architecture for llama-swap: $ARCH" >&2
                        exit 1
                        ;;
                esac

                ASSET="llama-swap_${{VERSION#v}}_linux_${{ASSET_ARCH}}.tar.gz"
                URL="https://github.com/mostlygeek/llama-swap/releases/download/$VERSION/$ASSET"
                TMP_DIR="$(mktemp -d)"
                trap 'rm -rf "$TMP_DIR"' EXIT

                curl -fsSL "$URL" -o "$TMP_DIR/$ASSET"
                printf '%s  %s\\n' "$SHA256" "$TMP_DIR/$ASSET" | sha256sum --check --status
                tar -xzf "$TMP_DIR/$ASSET" -C "$TMP_DIR"
                install -m 0755 "$TMP_DIR/llama-swap" "{self.install_dir}/llama-swap"
                printf '%s\\n' "$VERSION" > "$VERSION_FILE"
                """
            ],
            _sudo=True,
        )

        files.put(
            name="Render llama-swap config",
            src=io.StringIO(render_llama_swap_config()),
            dest=self.config_path,
            mode="644",
            _sudo=True,
        )

    def service(self):
        """Cut over the host to llama-swap on the public API port."""
        server.shell(
            name="Disable legacy llama-server service",
            commands=[
                """
                set -eu
                if systemctl list-unit-files llama-server.service >/dev/null 2>&1; then
                    systemctl disable --now llama-server.service || true
                fi
                """
            ],
            _sudo=True,
        )

        rocm = "/opt/rocm/lib:/opt/rocm/lib64"
        llama_cpp_on = VERSIONS["llama_cpp"].get("enabled")
        lib_path = f"/opt/llama-cpp:{rocm}" if llama_cpp_on else rocm
        unit = _SERVICE_UNIT.format(
            user=self.user,
            listen=self.listen,
            lib_path=lib_path,
            radiance_container=RADIANCE_CONTAINER,
        )
        files.put(
            name="Deploy llama-swap systemd unit",
            src=io.StringIO(unit),
            dest="/etc/systemd/system/llama-swap.service",
            mode="644",
            _sudo=True,
        )
        polkit = _POLKIT_RULE.format(user=self.user)
        files.put(
            name="Deploy polkit rule for llama-swap service management",
            src=io.StringIO(polkit),
            dest="/etc/polkit-1/rules.d/50-llama-swap.rules",
            mode="644",
            _sudo=True,
        )
        # Rotom keeps llama-swap down while its GPU window is open (overnight training), so a
        # deploy then must neither start nor restart it. The next window boundary starts it.
        gpu_window = gpu_window_open()
        systemd.service(
            name=(
                "Enable llama-swap (no restart: GPU lease window is open)"
                if gpu_window
                else "Enable and restart llama-swap"
            ),
            service="llama-swap",
            running=None if gpu_window else True,
            # Config is re-rendered every deploy; a plain `running=True` only
            # starts the unit if it's down, so it silently ignores config
            # changes on an already-running service. Always restart instead.
            restarted=not gpu_window,
            enabled=True,
            daemon_reload=True,
            _sudo=True,
        )

    def remove(self):
        """Remove llama-swap binaries and config."""
        server.shell(
            name="Disable llama-swap service",
            commands=["systemctl disable --now llama-swap.service || true"],
            _sudo=True,
        )
        files.directory(
            name=f"Remove {self.install_dir}",
            path=self.install_dir,
            present=False,
            _sudo=True,
        )
        files.directory(
            name=f"Remove {self.config_dir}",
            path=self.config_dir,
            present=False,
            _sudo=True,
        )
