"""XFCE desktop settings: Windows key menu, edge tiling, Ghostty on the bottom panel.

XFCE itself is not installed here. apply.sh runs as the deploying user.
"""

from pathlib import Path

from pyinfra.operations import apt, server

from modules.linux.module import HostModule

SCRIPT = Path(__file__).with_name("apply.sh")


class XfceModule(HostModule):
    """Installs Ghostty and xcape and applies the user's XFCE settings."""

    def install(self):
        """Install the terminal to pin and the Windows key helper."""
        apt.packages(
            name="Install Ghostty and xcape",
            packages=["ghostty", "xcape"],
            _sudo=True,
        )

    def update(self):
        """Apply the settings; unchanged settings are left as they are."""
        server.script(name="Apply XFCE settings", src=str(SCRIPT))

    def remove(self):
        """Remove the Windows key helper. Panel and window settings stay."""
        apt.packages(name="Remove xcape", packages=["xcape"], present=False, _sudo=True)
        server.shell(
            name="Remove the xcape autostart entry",
            commands=['rm -f "$HOME/.config/autostart/xcape-super.desktop"'],
        )
