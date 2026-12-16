-- Desktop: file manager and programs started at sign-in.
-- Plan and phases: Yuki's project/proposals/windows-desktop.md.
-- Removing a line here and running `yuki rebuild` puts back what was there before.

local arke = os.getenv("USERPROFILE") .. "\\.yuki\\apps\\arke\\current\\arke.exe"

yuki.packages {
  snowfort = { "arke" },
}

-- Folders, "Show in folder" and Win+E open Arke. Explorer stays the shell and keeps
-- the default taskbar. Its File Explorer icon still opens Explorer: unpin it, pin Arke.
yuki.shell {
  file_manager = "arke",
}

yuki.startup {
  { name = "Arke", command = '"' .. arke .. '" --background' },
}
