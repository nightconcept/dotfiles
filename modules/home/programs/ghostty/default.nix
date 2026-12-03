{
  config,
  lib,
  pkgs,
  ...
}: let
  # Import our custom lib functions
  moduleLib = import ../../../../lib/module {inherit lib;};
  inherit (moduleLib) mkBoolOpt;
in {
  options.modules.home.programs.ghostty = {
    enable = mkBoolOpt false "Enable Ghostty terminal emulator";
    configOnly = mkBoolOpt false "Enable Ghostty configuration only (without installing package)";
  };

  config = lib.mkIf (config.modules.home.programs.ghostty.enable || config.modules.home.programs.ghostty.configOnly) {
    programs.ghostty = {
      enable = true;
      # On non-NixOS Linux, disable systemd integration — the system-installed Ghostty
      # already ships its own valid service file in /usr/share/systemd/user/
      systemd.enable = lib.mkIf config.modules.home.programs.ghostty.configOnly false;
      # On macOS and non-NixOS Linux, use configOnly mode since ghostty is installed externally
      package = lib.mkIf (pkgs.stdenv.hostPlatform.isDarwin || config.modules.home.programs.ghostty.configOnly) (
        pkgs.runCommand "ghostty-dummy" {
          meta.mainProgram = "ghostty";
        } ''
          mkdir -p $out/bin
          touch $out/bin/ghostty
          chmod +x $out/bin/ghostty
        ''
      );

      # Settings shared with Windows live in common.ghostty, a plain Ghostty
      # config that the yuki-rendered Windows config also includes. Ghostty loads
      # config-file includes after this file, so only platform-specific keys
      # belong here.
      settings = {
        config-file = "${./common.ghostty}";

        # Tab Bar - disable macOS native tabs to work with tiling window managers
        gtk-tabs-location = "top";

        # macOS-specific: Disable native tabs to prevent window manager conflicts
        macos-non-native-fullscreen = true;
        macos-titlebar-style = "tabs";

        # Shell Integration - explicitly set to fish
        shell-integration = "fish";

        # Platform-specific keybindings
        keybind =
          if pkgs.stdenv.hostPlatform.isDarwin
          then [
            # macOS keybindings (CMD modifier)
            # Disable new_tab to avoid conflicts with tiling window managers (use splits instead)
            "cmd+t=unbind"
            "cmd+w=close_surface"
            "cmd+enter=toggle_fullscreen"
            "cmd+shift+left_bracket=previous_tab"
            "cmd+shift+right_bracket=next_tab"
            "cmd+k=clear_screen"
            "cmd+r=reload_config"

            # Disable cmd+1-9 to avoid conflicts with workspace switching
            "cmd+one=unbind"
            "cmd+two=unbind"
            "cmd+three=unbind"
            "cmd+four=unbind"
            "cmd+five=unbind"
            "cmd+six=unbind"
            "cmd+seven=unbind"
            "cmd+eight=unbind"
            "cmd+nine=unbind"
          ]
          else [
            # Linux keybindings (CTRL modifier)
            "ctrl+shift+t=new_tab"
            "ctrl+shift+w=close_surface"
            "ctrl+shift+enter=toggle_fullscreen"
            "ctrl+shift+left_bracket=previous_tab"
            "ctrl+shift+right_bracket=next_tab"
            "ctrl+shift+k=clear_screen"
            "ctrl+shift+r=reload_config"
          ];
      };
    };

    # On macOS, ensure ghostty is in PATH for shell integration
    home.sessionPath = lib.mkIf pkgs.stdenv.hostPlatform.isDarwin [
      "/Applications/Ghostty.app/Contents/MacOS"
    ];
  };
}
