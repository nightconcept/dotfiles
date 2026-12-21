"""Nightly container image scan for Debian and Ubuntu hosts (Terra).

Runs the same script as the NixOS module (modules/nixos/services/image-scan)
against the Trivy server on Vincent. Trivy comes from the dotfiles flake's
locked nixpkgs, so the client matches the server's version. The ignore list is
ignore.nix, evaluated on the deploying machine. Runbook: docs/docker.md,
"Image scanning".
"""

import io
import json
import subprocess
from pathlib import Path

from pyinfra import host
from pyinfra.facts.server import Home, Hostname
from pyinfra.operations import files, server, systemd

from modules.linux.module import HostModule

NIXOS_MODULE = Path(__file__).resolve().parents[2] / "nixos" / "services" / "image-scan"
SCRIPT = NIXOS_MODULE / "image_scan.py"
IGNORE_NIX = NIXOS_MODULE / "ignore.nix"
BASE = "/opt/image-scan"
SECRETS = "/etc/image-scan"
STATE = "/var/lib/image-scan"
NIX_PROFILE = "/nix/var/nix/profiles/default/etc/profile.d/nix-daemon.sh"
SOPS_FILE = "git/dotfiles/modules/nixos/security/sops/common.yaml"
DEFAULT_SERVER = "http://192.168.1.185:4954"
DEFAULT_GOTIFY = "http://192.168.1.185:8070"
# Same list as the NixOS module's publicContainers default.
PUBLIC_CONTAINERS = (
    "cloudflare-tunnel,traefik,vaultwarden,forgejo,jellyfin,audiobookshelf,seerr,"
    "zotero-webdav,bookorbit,artifacts,git-pages,opengist,obsidian-livesync"
)

# Decrypt into a root-only temp file so plaintext never reaches argv or pyinfra
# output. A missing secret warns but does not stop the deploy: the scan unit
# then fails, and Grafana's "systemd unit failed" alert reports it.
_SYNC_SECRET = """\
set -u
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
if SOPS_AGE_KEY_FILE={home}/.config/sops/age/keys.txt \\
    {home}/.nix-profile/bin/sops --decrypt --extract '["services"]["image_scan"]["{key}"]' \\
    {home}/{sops_file} > "$tmp" 2>/dev/null && [ -s "$tmp" ]; then
  cmp -s "$tmp" {dest} || install -m 600 -o root -g root "$tmp" {dest}
elif [ -f {dest} ]; then
  echo "WARNING: cannot decrypt services/image_scan/{key}; keeping {dest}"
else
  echo "WARNING: services/image_scan/{key} is not in sops yet; image-scan will fail until it is"
fi
"""


def render_service(
    hostname: str, server_url: str = DEFAULT_SERVER, gotify_url: str = DEFAULT_GOTIFY
) -> str:
    """Return the image-scan.service unit."""
    args = " ".join(
        [
            f"--host {hostname}",
            f"--server {server_url}",
            f"--token-file {SECRETS}/trivy_token",
            f"--state-dir {STATE}",
            f"--ignore-json {BASE}/ignore.json",
            f"--gotify-url {gotify_url}",
            f"--gotify-token-file {SECRETS}/gotify_token",
            f"--public {PUBLIC_CONTAINERS}",
            f"--trivy {BASE}/trivy/bin/trivy",
            "--docker /usr/bin/docker",
        ]
    )
    return (
        "# Managed by dotfiles (modules/linux/services/image_scan.py).\n"
        "[Unit]\n"
        "Description=Scan running container images for fixable HIGH and CRITICAL CVEs\n"
        "After=docker.service network-online.target\n"
        "Wants=network-online.target\n"
        "Requires=docker.service\n\n"
        "[Service]\n"
        "Type=oneshot\n"
        f"ExecStart=/usr/bin/python3 {BASE}/image_scan.py {args}\n"
        "StateDirectory=image-scan\n"
        "PrivateTmp=true\n"
        "Environment=TMPDIR=/var/tmp\n"
        "Nice=19\n"
        "IOSchedulingClass=idle\n"
        "TimeoutStartSec=3h\n"
    )


def render_timer(schedule: str = "*-*-* 05:30:00") -> str:
    """Return the image-scan.timer unit. 05:30 is after Terra's 23:00-04:00 GPU window."""
    return (
        "# Managed by dotfiles (modules/linux/services/image_scan.py).\n"
        "[Unit]\n"
        "Description=Nightly container image scan\n\n"
        "[Timer]\n"
        f"OnCalendar={schedule}\n"
        "RandomizedDelaySec=10min\n"
        "Persistent=false\n\n"
        "[Install]\n"
        "WantedBy=timers.target\n"
    )


def render_ignore_json() -> str:
    """Evaluate ignore.nix on the deploying machine and return it as JSON."""
    out = subprocess.run(
        ["nix", "eval", "--json", "--file", str(IGNORE_NIX)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return json.dumps(json.loads(out), indent=1, sort_keys=True) + "\n"


class ImageScanModule(HostModule):
    """Installs Trivy and the nightly image-scan timer."""

    def __init__(self, server_url: str = DEFAULT_SERVER, gotify_url: str = DEFAULT_GOTIFY):
        """Initialize the image-scan module.

        Args:
            server_url: Trivy server URL on Vincent.
            gotify_url: Gotify base URL on Vincent.
        """
        self.server_url = server_url
        self.gotify_url = gotify_url

    def install(self):
        """Build the flake-pinned Trivy into a root-owned out-link."""
        home = host.get_fact(Home)
        files.directory(name="Ensure image-scan directories", path=BASE, mode="755", _sudo=True)
        files.directory(path=SECRETS, mode="700", _sudo=True)
        server.shell(
            name="Build Trivy from the dotfiles flake's nixpkgs",
            commands=[
                f". {NIX_PROFILE} && nix build --inputs-from {home}/git/dotfiles "
                f"nixpkgs#trivy --out-link {BASE}/trivy"
            ],
            _sudo=True,
        )

    def update(self):
        """Deploy the script, ignore list, secrets and units."""
        home = host.get_fact(Home)
        files.put(
            name="Deploy image-scan script",
            src=str(SCRIPT),
            dest=f"{BASE}/image_scan.py",
            mode="755",
            _sudo=True,
        )
        files.put(
            name="Deploy image-scan ignore list",
            src=io.StringIO(render_ignore_json()),
            dest=f"{BASE}/ignore.json",
            mode="644",
            _sudo=True,
        )
        server.shell(
            name="Sync image-scan secrets from SOPS",
            commands=[
                _SYNC_SECRET.format(
                    home=home, sops_file=SOPS_FILE, key=key, dest=f"{SECRETS}/{key}"
                )
                for key in ("trivy_token", "gotify_token")
            ],
            _sudo=True,
        )
        files.put(
            name="Deploy image-scan.service",
            src=io.StringIO(
                render_service(host.get_fact(Hostname), self.server_url, self.gotify_url)
            ),
            dest="/etc/systemd/system/image-scan.service",
            mode="644",
            _sudo=True,
        )
        files.put(
            name="Deploy image-scan.timer",
            src=io.StringIO(render_timer()),
            dest="/etc/systemd/system/image-scan.timer",
            mode="644",
            _sudo=True,
        )

    def service(self):
        """Enable the timer (the service only runs from it)."""
        systemd.service(
            name="Enable image-scan.timer",
            service="image-scan.timer",
            running=True,
            enabled=True,
            daemon_reload=True,
            _sudo=True,
        )

    def remove(self):
        """Stop the timer and remove the files. Keeps the state directory."""
        systemd.service(
            name="Stop image-scan.timer",
            service="image-scan.timer",
            running=False,
            enabled=False,
            _sudo=True,
        )
        for path in ("image-scan.service", "image-scan.timer"):
            files.file(path=f"/etc/systemd/system/{path}", present=False, _sudo=True)
        files.directory(path=BASE, present=False, _sudo=True)
        files.directory(path=SECRETS, present=False, _sudo=True)
