# Merlin - Mac Mini M1 (desktop)
{pkgs, ...}: {
  # Enable Darwin modules for desktop
  modules.darwin = {
    core.enable = true;
    homebrew = {
      enable = true;
      systemType = "desktop";
      extraCasks = [
        "ungoogled-chromium"
        "rustdesk"
      ];
    };
    systemSettings = {
      enable = true;
      systemType = "desktop";
    };
    # Forgejo CI runner (native macOS jobs + Linux containers in Colima).
    # Setup and token: docs/forgejo-runner-darwin.md
    forgejoRunner = {
      enable = true;
      runnerName = "merlin";
    };
  };
}
