-- Desktop: file manager, programs started at sign-in, and taskbar pins.
-- Plan and phases: Yuki's project/proposals/windows-desktop.md.
-- Removing a line here and running `yuki rebuild` puts back what was there before.

local arke = os.getenv("USERPROFILE") .. "\\.yuki\\apps\\arke\\current\\arke.exe"

yuki.packages {
  snowfort = { "arke" },
}

-- Folders, "Show in folder" and Win+E open Arke. Explorer stays the shell and keeps
-- the default taskbar. Its File Explorer icon still opens Explorer, so it isn't pinned below.
yuki.shell {
  file_manager = "arke",
}

yuki.startup {
  { name = "Arke", command = '"' .. arke .. '" --background' },
}

-- Taskbar pins, left to right, applied through the Start Layout policy (Explorer restarts).
-- Pins can still be added, removed and moved by hand; one removed by hand stays removed until
-- its generation changes: { "<id or path>", generation = 2 }. App IDs: Get-StartApps.
yuki.taskbar {
  pins = {
    "308046B0AF4A39CB", -- Firefox
    "%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\Yuki Apps\\Arke.lnk",
  },
}
