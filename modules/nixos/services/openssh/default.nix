# OpenSSH server configuration module
{
  config,
  lib,
  ...
}:
with lib; let
  cfg = config.modules.nixos.services.openssh;
in {
  options.modules.nixos.services.openssh = {
    enable = mkOption {
      type = types.bool;
      default = true;
      description = "Enable OpenSSH server with secure defaults";
    };

    port = mkOption {
      type = types.int;
      default = 22;
      description = "SSH port";
    };

    permitRootLogin = mkOption {
      type = types.str;
      default = "no";
      description = "Whether to permit root login";
    };

    passwordAuthentication = mkOption {
      type = types.bool;
      default = false;
      description = "Whether to allow password authentication. Off: log in with the key in core/users.";
    };
  };

  config = mkIf cfg.enable {
    services.openssh = {
      enable = true;
      ports = [cfg.port];

      settings = {
        # Security hardening
        PermitRootLogin = cfg.permitRootLogin;
        PasswordAuthentication = cfg.passwordAuthentication;
        KbdInteractiveAuthentication = false;

        # Keys only unless passwordAuthentication is set for a host.
        PubkeyAuthentication = true;

        # Disable unused authentication methods
        ChallengeResponseAuthentication = false;
        UsePAM = true; # Account and session checks; password login is off by default

        # Connection limits
        MaxAuthTries = 3;
        ClientAliveInterval = 60;
        ClientAliveCountMax = 3;

        # Protocol settings
        Protocol = 2;
        X11Forwarding = false;
        AllowTcpForwarding = "yes";
        GatewayPorts = "no";

        # Logging
        LogLevel = "INFO";
      };

      # Open firewall for SSH
      openFirewall = true;
    };
  };
}
