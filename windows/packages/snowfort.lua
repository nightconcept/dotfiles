yuki.packages {
  snowfort = {
    {
      name = "ghostty-windows",
      -- Rendered by yuki into %LOCALAPPDATA%\ghostty\config.ghostty (the
      -- package's "main" config slot). Shared settings stay in common.ghostty,
      -- which Nix also includes on macOS/Linux; Ghostty loads it after these
      -- keys and reloads it live with Ctrl+Shift+R.
      config = {
        main = {
          settings = {
            -- The port loads its bundled PowerShell integration automatically.
            command = "pwsh",
            ["shell-integration"] = "detect",
            -- CTRL modifier, matching Linux.
            keybind = {
              "ctrl+shift+t=new_tab",
              "ctrl+shift+w=close_surface",
              "ctrl+shift+enter=toggle_fullscreen",
              "ctrl+shift+left_bracket=previous_tab",
              "ctrl+shift+right_bracket=next_tab",
              "ctrl+shift+k=clear_screen",
              "ctrl+shift+r=reload_config",
            },
            ["config-file"] = yuki.path("modules/home/programs/ghostty/common.ghostty"),
          },
        },
      },
    },
    "ember",
    "neo-writer",
  },
}
