# macOS system settings configuration
{
  config,
  lib,
  ...
}:
with lib; let
  cfg = config.modules.darwin.systemSettings;
in {
  options.modules.darwin.systemSettings = {
    enable = mkEnableOption "macOS system settings";

    systemType = mkOption {
      type = types.enum ["laptop" "desktop"];
      default = "laptop";
      description = "Type of system (affects dock and other settings)";
    };

    autoLoginUser = mkOption {
      type = types.nullOr types.str;
      default = null;
      description = ''
        User to log in automatically at boot. This sets the preference only:
        macOS stores the login password in /etc/kcpassword, which Nix cannot
        create. Turn on Automatic login once in System Settings > Users &
        Groups. macOS refuses auto login while FileVault is on.
      '';
    };

    neverSleep = mkOption {
      type = types.bool;
      default = false;
      description = "Never sleep the computer or display, so the Mac stays reachable (headless desktops).";
    };

    restartAfterPowerFailure = mkOption {
      type = types.bool;
      default = false;
      description = "Power the Mac back on after a power failure (headless desktops).";
    };
  };

  config = mkIf cfg.enable {
    power.restartAfterPowerFailure = mkIf cfg.restartAfterPowerFailure true;
    power.sleep = mkIf cfg.neverSleep {
      computer = "never";
      display = "never";
    };

    system.defaults = {
      loginwindow.autoLoginUser = cfg.autoLoginUser;

      # Global settings
      NSGlobalDomain = {
        _HIHideMenuBar = false;
      };

      # Finder settings
      finder = {
        FXDefaultSearchScope = "SCcf";
        AppleShowAllExtensions = true;
        FXEnableExtensionChangeWarning = false;
        ShowStatusBar = true;
      };

      # Dock settings based on system type
      dock =
        if cfg.systemType == "desktop"
        then {
          # Desktop dock settings - close to macOS defaults
          autohide = false;
          autohide-delay = 0.5;
          autohide-time-modifier = 0.5;
          show-recents = true;
          static-only = false;
          tilesize = 48;
          magnification = false;
          largesize = 64;
          orientation = "bottom";
          mineffect = "genie";
        }
        else {
          # Laptop dock settings - minimal and autohide
          autohide = true;
          autohide-delay = 0.0;
          autohide-time-modifier = 0.0;
          show-recents = false;
          static-only = true;
        };
    };
  };
}
