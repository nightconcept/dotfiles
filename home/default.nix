# Main home-manager configuration selector
{
  config,
  lib,
  pkgs,
  hostname ? "",
  osConfig ? null,
  ...
}: let
  # Define profile mappings for each host
  profileMap = {
    # NixOS hosts
    tidus = {
      profiles = [./profiles/nixos-laptop.nix];
      username = "danny";
      homeDirectory = "/home/danny";
      extraImports = [];
      extraConfig = {
        targets.genericLinux.enable = true;
        home.pointerCursor.enable = true;
        home.packages = [pkgs.github-copilot-cli];
        # Stay reachable over ssh on battery: no idle suspend (see hosts/nixos/tidus).
        desktops.hyprland.idle.suspendOnBattery = false;
      };
    };

    aerith = {
      profiles = [./profiles/server.nix];
      username = "danny";
      homeDirectory = "/home/danny";
      extraImports = [];
      extraConfig = {
        home.pointerCursor.enable = false;
      };
    };

    barrett = {
      profiles = [./profiles/server.nix];
      username = "danny";
      homeDirectory = "/home/danny";
      extraImports = [];
      extraConfig = {};
    };

    rinoa = {
      profiles = [./profiles/server.nix];
      username = "danny";
      homeDirectory = "/home/danny";
      extraImports = [];
      extraConfig = {};
    };

    vincent = {
      profiles = [./profiles/server.nix];
      username = "danny";
      homeDirectory = "/home/danny";
      extraImports = [];
      extraConfig = {};
    };

    yuffie = {
      profiles = [./profiles/server.nix];
      username = "danny";
      homeDirectory = "/home/danny";
      extraImports = [];
      extraConfig = {};
    };

    terra = {
      profiles = [./profiles/linux-desktop.nix];
      username = "danny";
      homeDirectory = "/home/danny";
      extraImports = [];
      extraConfig = {
        targets.genericLinux.enable = true;
        modules.home.programs.openrig.enable = true;
        # Ghostty is installed by apt. The configOnly stub package would shadow it on PATH.
        programs.ghostty.package = lib.mkForce null;
        # Ghostty opens a non-login shell, which skips the exec fish in .bash_profile.
        programs.ghostty.settings.command = "/home/danny/.nix-profile/bin/fish";
        modules.home.programs.t3code = {
          enable = true;
          hermes.enable = true;
        };
        # NoMachine shows a black screen while the GNOME Wayland session is locked.
        dconf.settings."org/gnome/desktop/screensaver" = {
          lock-enabled = false;
          ubuntu-lock-on-suspend = false;
        };
      };
    };

    # Darwin hosts
    waver = {
      profiles = [./profiles/darwin-laptop.nix];
      username = "danny";
      homeDirectory = "/Users/danny";
      extraImports = [];
      extraConfig = {};
    };

    auron = {
      profiles = [./profiles/darwin-desktop.nix];
      username = "danny";
      homeDirectory = "/Users/danny";
      extraImports = [];
      extraConfig = {};
    };

    yuna = {
      profiles = [./profiles/darwin-desktop.nix];
      username = "danny";
      homeDirectory = "/Users/danny";
      extraImports = [];
      extraConfig = {};
    };

    # Generic standalone home-manager configurations
    desktop = {
      profiles = [./profiles/linux-desktop.nix];
      username = builtins.getEnv "USER";
      homeDirectory = builtins.getEnv "HOME";
      extraImports = [];
      extraConfig = {
        targets.genericLinux.enable = true;
      };
    };

    laptop = {
      profiles = [./profiles/nixos-laptop.nix];
      username = builtins.getEnv "USER";
      homeDirectory = builtins.getEnv "HOME";
      extraImports = [];
      extraConfig = {
        targets.genericLinux.enable = true;
      };
    };

    server = {
      profiles = [./profiles/server.nix];
      username = builtins.getEnv "USER";
      homeDirectory = builtins.getEnv "HOME";
      extraImports = [];
      extraConfig = {};
    };

    wsl = {
      profiles = [./profiles/server.nix];
      username = builtins.getEnv "USER";
      homeDirectory = builtins.getEnv "HOME";
      extraImports = [];
      extraConfig.modules.home.programs = {
        herdr.enable = true;
        openrig.enable = true;
      };
    };

    # Default fallback
    default = {
      profiles = [./profiles/server.nix];
      username = builtins.getEnv "USER";
      homeDirectory = builtins.getEnv "HOME";
      extraImports = [];
      extraConfig = {};
    };
  };

  # Get the configuration for the current host
  hostConfig = profileMap.${hostname} or profileMap.default;
in
  {
    imports =
      [./profiles/base.nix]
      ++ hostConfig.profiles
      ++ hostConfig.extraImports;

    home =
      lib.optionalAttrs (hostConfig.username != "") {
        username = lib.mkForce hostConfig.username;
      }
      // lib.optionalAttrs (hostConfig.homeDirectory != "") {
        homeDirectory = lib.mkForce hostConfig.homeDirectory;
      };
  }
  // hostConfig.extraConfig
