"""Kernel policy that lets unprivileged programs count their own instructions."""

import io

from pyinfra.operations import files, server

from ..module import HostModule

_CONFIG_PATH = "/etc/sysctl.d/60-perf-counters.conf"
# 2 is the kernel's own default: a user counts their own programs, never the
# kernel or other users. Ubuntu ships 4, which blocks that too.
_CONFIG = "kernel.perf_event_paranoid = 2\n"


class PerfCountersModule(HostModule):
    """Keep user-space perf counters on; Boba's land gate counts instructions."""

    def install(self):
        """The setting needs no package."""

    def update(self):
        """Write the setting that systemd-sysctl applies at boot."""
        files.put(
            name="Allow user-space perf counters",
            src=io.StringIO(_CONFIG),
            dest=_CONFIG_PATH,
            mode="644",
            _sudo=True,
        )

    def service(self):
        """Apply the setting now."""
        server.shell(
            name="Load the perf counter setting",
            commands=[f"sysctl -p {_CONFIG_PATH}"],
            _sudo=True,
        )

    def remove(self):
        """Go back to Ubuntu's default at the next boot."""
        files.file(
            name="Remove the perf counter setting",
            path=_CONFIG_PATH,
            present=False,
            _sudo=True,
        )
