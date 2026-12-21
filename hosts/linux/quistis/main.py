"""Quistis (formerly cloud) — Debian Docker host with a Windows Forgejo Actions runner.

Deploy the complete host with: just quistis
"""

from modules.linux.programs.docker import DockerModule
from modules.linux.programs.windows_runner.module import WindowsRunnerModule
from modules.linux.services.alloy import AlloyModule
from modules.linux.services.egress_watch import EgressWatchModule
from modules.linux.services.headless import HeadlessModule
from modules.linux.services.unattended_upgrades import UnattendedUpgradesModule

UnattendedUpgradesModule().deploy()
# The desktop (KDE, NoMachine) stays installed but off; its RAM goes to the
# Windows VM. To turn it back on: HeadlessModule().remove() (docs/quistis.md).
HeadlessModule().deploy()
DockerModule().deploy()
# UNTESTED: quistis was offline when this was added (2026-12-21). docs/security.md#egress-watch
EgressWatchModule(host="quistis").deploy()
WindowsRunnerModule().deploy()
# Docker here uses the default json-file log driver.
AlloyModule(docker=True).deploy()
