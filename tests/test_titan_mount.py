"""Check the Titan mount options."""

import unittest

from modules.linux.services.titan_mount import TitanMountModule


class TitanMountTest(unittest.TestCase):
    """The hard option reaches the mount unit only when asked for."""

    def test_hard_option(self):
        """hard=True adds the option; the default leaves the CIFS default."""
        self.assertIn("mount-timeout=10,hard\n", TitanMountModule(hard=True).mount_unit())
        self.assertIn("mount-timeout=10\n", TitanMountModule().mount_unit())


if __name__ == "__main__":
    unittest.main()
