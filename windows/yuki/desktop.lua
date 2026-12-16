-- Desktop: file manager, programs started at sign-in, and taskbar pins.
-- Plan and phases: Yuki's project/proposals/windows-desktop.md.
-- Removing a line here and running `yuki rebuild` puts back what was there before.

local arke = os.getenv("USERPROFILE") .. "\\.yuki\\apps\\arke\\current\\arke.exe"

-- app_id: Arke's taskbar ID, given to its Yuki Apps shortcut so the pinned shortcut and Arke's
-- windows share one taskbar button. A portable Arke takes it from its exe path; it is
-- `taskbar_pins_id` in %APPDATA%\Arke\settings.json. If Arke changes it, the buttons split again:
-- update it here and bump the Arke pin's generation below.
yuki.packages {
  snowfort = { { name = "arke", app_id = "Koimsurai.Arke.7c2e6790a9f90911" } },
}

-- Folders and "Show in folder" open Arke. Explorer stays the shell. Its File Explorer icon
-- still opens Explorer, so it isn't pinned below. This build sends Win+E straight to Explorer;
-- only Arke's keyboard hook catches it, and that needs Arke's own "Open folders in Arke"
-- (`open_folders_in_arke` in %APPDATA%\Arke\settings.json), set once by hand: Arke rewrites
-- that file, so Yuki can't own it. Yuki writes the same registry values Arke does with it on.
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
    -- generation 2: pinned again once the shortcut carried Arke's app_id.
    { "%APPDATA%\\Microsoft\\Windows\\Start Menu\\Programs\\Yuki Apps\\Arke.lnk", generation = 2 },
  },
}
