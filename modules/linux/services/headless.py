"""Headless module: boot to text mode and stop desktop services.

The desktop stays installed. remove() turns it back on.
"""

from pyinfra.operations import server, systemd

from ..module import HostModule

# Desktop and peripheral services a server does not need. Each is stopped and
# disabled, not uninstalled.
DEFAULT_SERVICES = (
    "display-manager",  # alias of the installed manager (sddm, gdm, ...)
    "nxserver",  # NoMachine
    "cups",
    "cups-browsed",
    "bluetooth",
    "ModemManager",
)


class HeadlessModule(HostModule):
    """Runs a desktop-installed Debian host without its desktop.

    Sets the default systemd target to multi-user.target and stops and
    disables the desktop services. Packages stay installed, so remove()
    restores the graphical target and starts the services again.
    """

    def __init__(self, services: tuple[str, ...] = DEFAULT_SERVICES):
        """Configure which services to turn off.

        Args:
            services: systemd units to stop and disable. A unit that is not
                installed is skipped.
        """
        self._services = services

    def install(self):
        """Nothing to install: the module only changes what runs."""

    def update(self):
        """Boot to text mode."""
        server.shell(
            name="Boot to multi-user.target (text mode)",
            commands=[
                "systemctl get-default | grep -qx multi-user.target"
                " || systemctl set-default multi-user.target"
            ],
            _sudo=True,
        )

    def service(self):
        """Stop and disable the desktop services that are installed."""
        for unit in self._services:
            if unit == "display-manager":
                # Only graphical.target pulls the display manager in, so text
                # mode keeps it down at boot. Stop it, but keep its alias:
                # disabling would delete display-manager.service and remove()
                # could no longer find the manager.
                server.shell(
                    name="Stop the display manager",
                    commands=["systemctl stop display-manager.service || true"],
                    _sudo=True,
                )
                continue
            server.shell(
                name=f"Stop and disable {unit}",
                commands=[
                    f"if systemctl cat {unit}.service >/dev/null 2>&1; then"
                    f" systemctl disable --now {unit}.service; fi"
                ],
                _sudo=True,
            )

    def remove(self):
        """Turn the desktop back on: graphical target and services."""
        server.shell(
            name="Boot to graphical.target",
            commands=["systemctl set-default graphical.target"],
            _sudo=True,
        )
        for unit in self._services:
            if unit == "display-manager":
                systemd.service(
                    name="Start the display manager",
                    service="display-manager",
                    running=True,
                    _sudo=True,
                )
                continue
            server.shell(
                name=f"Enable and start {unit}",
                commands=[
                    f"if systemctl cat {unit}.service >/dev/null 2>&1; then"
                    f" systemctl enable --now {unit}.service; fi"
                ],
                _sudo=True,
            )
