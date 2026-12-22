{
  config,
  lib,
  pkgs,
  ...
}: {
  config = lib.mkIf (config.desktops.hyprland.enable or false) {
    # Install gnome-keyring and libsecret for secret management
    home.packages = with pkgs; [
      gnome-keyring
      libsecret
      seahorse # GUI for managing keyring
    ];

    # Enable gnome-keyring service
    services.gnome-keyring = {
      enable = true;
      components = ["pkcs11" "secrets" "ssh"];
    };

    # Set up environment variables for secret service
    home.sessionVariables = {
      SSH_AUTH_SOCK = "$XDG_RUNTIME_DIR/keyring/ssh";
    };

    # Start gnome-keyring with Hyprland (Lua config: see hyprland.nix)
    wayland.windowManager.hyprland.extraConfig = lib.mkAfter ''
      hl.on("hyprland.start", function()
        hl.exec_cmd("gnome-keyring-daemon --start --components=pkcs11,secrets,ssh")
        hl.exec_cmd("dbus-update-activation-environment --systemd DISPLAY WAYLAND_DISPLAY SWAYSOCK XDG_CURRENT_DESKTOP")
        hl.exec_cmd("dbus-update-activation-environment --systemd --all")
      end)
    '';
  };
}
