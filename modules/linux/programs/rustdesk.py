"""RustDesk remote desktop client and host for Debian and Ubuntu hosts.

Installs the upstream .deb pinned to one release and verified by SHA-256, so a
changed or tampered download fails the deploy. The package ships and starts
rustdesk.service, which lets this host accept connections. The ID server,
relay, and public key of our server on Rinoa are set through `rustdesk
--option` (as root, over the running service), not by editing the config file,
which RustDesk rewrites. The permanent password comes from SOPS
(services/rustdesk/password) and is set only when it changes. Runbook:
docs/rustdesk.md.
"""

from pyinfra import host
from pyinfra.facts.server import Home
from pyinfra.operations import apt, server, systemd

from modules.linux.module import HostModule

VERSION = "1.5.5"
SHA256 = "351ad84e10042e061170287ef5332c9fd8d2c8a41596441ea1fefbc452f4f26f"
URL = f"https://github.com/rustdesk/rustdesk/releases/download/{VERSION}/rustdesk-{VERSION}-x86_64.deb"

# Our self-hosted server on Rinoa (docs/docker.md). The key is the server's public
# key, which every client needs; it is not a secret.
SERVER_OPTIONS = {
    "custom-rendezvous-server": "192.168.1.110",
    "relay-server": "192.168.1.110",
    "key": "b4WEIBcY5rHeSGXwrH8B+nEcD1uQEMj0zRiOFbK8YUM=",
}


def install_script(version: str = VERSION, sha256: str = SHA256, url: str = URL) -> str:
    """Return the shell script that installs one pinned RustDesk release.

    The script does nothing when that version is already installed. Otherwise
    it downloads the .deb into a private temp directory, checks the SHA-256,
    and installs it with apt so dependencies come along.

    Args:
        version: The RustDesk release to install, such as "1.5.5".
        sha256: The expected SHA-256 of the .deb.
        url: Where to download the .deb.

    Returns:
        A script for `sh -c`.
    """
    return (
        "set -eu\n"
        "have=$(dpkg-query -W -f='${Version}' rustdesk 2>/dev/null || true)\n"
        f"if [ \"$have\" = '{version}' ]; then exit 0; fi\n"
        "tmp=$(mktemp -d)\n"
        "trap 'rm -rf \"$tmp\"' EXIT\n"
        f"curl -fsSL -o \"$tmp/rustdesk.deb\" '{url}'\n"
        f"echo '{sha256}  '\"$tmp/rustdesk.deb\" | sha256sum -c -\n"
        'chmod 644 "$tmp/rustdesk.deb"\n'
        'apt-get install -y --allow-downgrades "$tmp/rustdesk.deb"\n'
    )


SOPS_FILE = "git/dotfiles/modules/nixos/security/sops/common.yaml"
PASSWORD_MARKER = "/etc/rustdesk/password.sha256"

# Decrypt into a root-only temp file so the plaintext never reaches pyinfra output. The
# password does reach rustdesk's argv for a moment, because `rustdesk --password` takes
# no other input. Only a hash of it is kept, to skip the call when nothing changed. A
# missing secret warns but does not stop the deploy.
PASSWORD_SCRIPT = """\
set -u
tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
if ! SOPS_AGE_KEY_FILE={home}/.config/sops/age/keys.txt \\
    {home}/.nix-profile/bin/sops --decrypt --extract '["services"]["rustdesk"]["password"]' \\
    {home}/{sops_file} > "$tmp" 2>/dev/null || [ ! -s "$tmp" ]; then
  echo "WARNING: services/rustdesk/password is not in sops; RustDesk keeps its current password"
  exit 0
fi
want=$(sha256sum "$tmp" | cut -d' ' -f1)
[ -n "$want" ] || {{ echo "ERROR: cannot hash the RustDesk password" >&2; exit 1; }}
[ "$(cat {marker} 2>/dev/null)" = "$want" ] && exit 0
rustdesk --password "$(tr -d '\\n' < "$tmp")" | grep -q Done
install -d -m 700 /etc/rustdesk
printf '%s\\n' "$want" > {marker}
chmod 600 {marker}
echo "RustDesk permanent password updated from sops"
"""


def password_script(home: str) -> str:
    """Return the shell script that sets the permanent password from SOPS.

    Args:
        home: Home directory that holds the age key, the sops binary, and the repo.

    Returns:
        A script for `sh -c`, to run as root.
    """
    return PASSWORD_SCRIPT.format(home=home, sops_file=SOPS_FILE, marker=PASSWORD_MARKER)


def options_script(options: dict[str, str] = SERVER_OPTIONS) -> str:
    """Return the shell script that points RustDesk at our server.

    It waits for the service to answer, then sets each option only when the
    current value differs, so a repeat deploy changes nothing.

    Args:
        options: RustDesk option names and the values to set.

    Returns:
        A script for `sh -c`, to run as root.
    """
    lines = [
        "set -eu",
        "i=0",
        "until rustdesk --get-id >/dev/null 2>&1; do",
        "  i=$((i + 1))",
        '  [ "$i" -le 30 ] || { echo "RustDesk service did not answer" >&2; exit 1; }',
        "  sleep 2",
        "done",
    ]
    for name, value in options.items():
        get = f"rustdesk --option '{name}'"
        lines.append(f"[ \"$({get})\" = '{value}' ] || {get} '{value}'")
    return "\n".join(lines) + "\n"


class RustDeskModule(HostModule):
    """Installs the pinned RustDesk .deb and keeps its service running."""

    def install(self):
        """Install the pinned RustDesk release if it is not already installed."""
        apt.packages(
            name="Install RustDesk download prerequisites",
            packages=["ca-certificates", "curl"],
            _sudo=True,
        )
        server.shell(
            name=f"Install RustDesk {VERSION} (SHA-256 verified)",
            commands=[install_script()],
            _sudo=True,
        )

    def update(self):
        """Nothing to do: the release is pinned. Bump VERSION and SHA256 to upgrade."""

    def service(self):
        """Enable and start rustdesk.service so this host accepts connections."""
        systemd.service(
            name="Enable RustDesk service",
            service="rustdesk.service",
            running=True,
            enabled=True,
            _sudo=True,
        )
        server.shell(
            name="Point RustDesk at the Rinoa server",
            commands=[options_script()],
            _sudo=True,
        )
        server.shell(
            name="Set the RustDesk permanent password from SOPS",
            commands=[password_script(host.get_fact(Home))],
            _sudo=True,
        )

    def remove(self):
        """Purge RustDesk. Per-user settings in ~/.config/rustdesk stay."""
        apt.packages(
            name="Remove RustDesk",
            packages=["rustdesk"],
            present=False,
            extra_uninstall_args="--purge",
            _sudo=True,
        )
