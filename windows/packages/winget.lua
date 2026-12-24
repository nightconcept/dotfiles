-- WinUtil's install list (Microsoft.OneDrive left it: kept absent below).
yuki.packages {
  winget = {
    "Mozilla.Firefox",
    "Valve.Steam",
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
