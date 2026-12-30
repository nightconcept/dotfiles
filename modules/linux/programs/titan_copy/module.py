"""Install titan-copy, a checksum-verified copy from Terra to Titan."""

import os

from pyinfra.operations import files

from modules.linux.module import HostModule

_DEST = "/usr/local/bin/titan-copy"


class TitanCopyModule(HostModule):
    """Install the titan-copy command. It needs SSH access to mog."""

    def install(self):
        """Install the script."""
        files.put(
            name=f"Install {_DEST}",
            src=os.path.join(os.path.dirname(__file__), "titan-copy.sh"),
            dest=_DEST,
            mode="755",
            _sudo=True,
        )

    def update(self):
        """Nothing to update; install replaces a changed script."""

    def remove(self):
        """Remove the script."""
        files.file(name=f"Remove {_DEST}", path=_DEST, present=False, _sudo=True)
