-- WinUtil's install list (Microsoft.OneDrive left it: kept absent below).
yuki.packages {
  winget = {
    "Mozilla.Firefox",
    "Oracle.VirtualBox",
    "Valve.Steam",
    "Ubisoft.Connect",
    "ElectronicArts.EADesktop",
    -- Samsung Magician: WinUtil's Samsung.SamsungMagician is no longer in the winget
    -- source; the Microsoft Store (msstore) has it under this id.
    "XPDDT99J9GKB5C",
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
