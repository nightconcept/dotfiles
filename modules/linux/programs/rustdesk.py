"""RustDesk remote desktop client and host for Debian and Ubuntu hosts.

Installs the upstream .deb pinned to one release and verified by SHA-256, so a
changed or tampered download fails the deploy. The package ships and starts
rustdesk.service, which lets this host accept connections. The ID server,
relay, and public key of our server on Rinoa are set through `rustdesk
--option` (as root, over the running service), not by editing the config file,
which RustDesk rewrites. The permanent password is never set here. Runbook:
docs/rustdesk.md.
"""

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

    def remove(self):
        """Purge RustDesk. Per-user settings in ~/.config/rustdesk stay."""
        apt.packages(
            name="Remove RustDesk",
            packages=["rustdesk"],
            present=False,
            extra_uninstall_args="--purge",
            _sudo=True,
        )
