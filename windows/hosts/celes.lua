-- celes only: extras the HTPC (vivi) has no use for.
yuki.packages {
  winget = {
    "Oracle.VirtualBox",
    "Ubisoft.Connect",
    "ElectronicArts.EADesktop",
  },
}

-- Dev and creative tools the HTPC (vivi) doesn't need.
yuki.packages {
  scoop = {
    "go",
    "opencode",
    "rustup",
    "syncthing",
    "v",
    { name = "etcher", bucket = "extras" },
    { name = "handbrake", bucket = "extras" },
    { name = "obsidian", bucket = "extras" },
    { name = "subtitleedit", bucket = "extras" },
    { name = "tightvnc", bucket = "extras" },
    { name = "zoom", bucket = "extras" },
    { name = "zotero", bucket = "extras" },
  },
}
