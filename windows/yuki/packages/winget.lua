-- WinUtil's install list. Not declared: ElectronicArts.EADesktop and
-- Samsung.SamsungMagician (not installed on celes; add them back to install),
-- and Microsoft.OneDrive (removed).
yuki.packages {
  winget = {
    "Mozilla.Firefox",
    "Oracle.VirtualBox",
    "Valve.Steam",
    "Ubisoft.Connect",
  },
}

-- Kept absent: uninstalled when present.
yuki.packages {
  remove = {
    winget = { "Microsoft.OneDrive" },
    -- Flow Launcher: dropped. Arke: Snowfort installs it now (desktop.lua).
    scoop = { "flow-launcher", "arke" },
  },
}
