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
    # Forgejo CI runner: the macOS pool of the label contract (docs/forgejo-runners.md).
    # Host jobs only. Linux jobs go to vincent; Colima's VM would take half of
    # the 8 GB that Xcode and Metal builds need. Setup: docs/forgejo-runner-darwin.md
    forgejoRunner = {
      enable = true;
      runnerName = "auron";
      uuid = "244f4ab4-2ecf-4570-9e6a-d6163a54f890";
      capacity = 1;
      colima.enable = false;
    };
  };

  # Install macOS updates automatically. Auto login brings the runner back after the restart.
  system.defaults.SoftwareUpdate.AutomaticallyInstallMacOSUpdates = true;
}
