# Auron - Mac Mini M1 (desktop)
{pkgs, ...}: {
  # Enable Darwin modules for desktop
  modules.darwin = {
    core.enable = true;
    homebrew = {
      enable = true;
      systemType = "desktop";
      # Mostly headless: skip chat, media, and window-switcher apps.
      excludeCasks = ["alt-tab" "discord" "plex" "vlc" "zotero"];
      extraCasks = [
        "ungoogled-chromium"
        "rustdesk"
      ];
    };
    systemSettings = {
      enable = true;
      systemType = "desktop";
      # Unattended recovery: FileVault must stay off for auto login to work.
      autoLoginUser = "danny";
      restartAfterPowerFailure = true;
      neverSleep = true;
    };
    # Forgejo CI runner (native macOS jobs + Linux containers in Colima).
    # Setup and token: docs/forgejo-runner-darwin.md
    forgejoRunner = {
      enable = true;
      runnerName = "auron";
    };
  };

  # Install macOS updates automatically. Auto login brings the runner back after the restart.
  system.defaults.SoftwareUpdate.AutomaticallyInstallMacOSUpdates = true;
}
