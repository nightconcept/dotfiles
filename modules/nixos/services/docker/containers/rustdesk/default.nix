# RustDesk self-hosted server (hbbs ID/rendezvous + hbbr relay)
{
  config,
  lib,
  pkgs,
  ...
}: let
  cfg = config.modules.nixos.docker.containers.rustdesk;
  containerName = "rustdesk";
  containerPath = "/var/lib/docker-containers/${containerName}";
in {
  options.modules.nixos.docker.containers.rustdesk = {
    enable = lib.mkEnableOption "RustDesk server (hbbs and hbbr)";

    relayHost = lib.mkOption {
      type = lib.types.str;
      default = "192.168.1.110";
      description = "Address clients use to reach the relay (hbbr): Rinoa's LAN IP, also reachable over the Tailscale subnet route.";
    };

    dataPath = lib.mkOption {
      type = lib.types.str;
      default = "/home/danny/docker/rustdesk/data";
      description = "Holds the server key pair (id_ed25519, id_ed25519.pub) and the peer database.";
    };

    imageTag = lib.mkOption {
      type = lib.types.str;
      default = "latest";
      description = "rustdesk/rustdesk-server image tag";
    };

    alwaysUseRelay = lib.mkOption {
      type = lib.types.bool;
      default = false;
      description = "Force all sessions through the relay instead of direct P2P.";
    };

    enableWatchtower = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Let Watchtower update the images.";
    };
  };

  config = lib.mkIf cfg.enable {
    virtualisation.docker.enable = true;

    systemd.tmpfiles.rules = [
      "d ${containerPath} 0755 root root -"
      "d /home/danny/docker/rustdesk 0755 danny users -"
      "d ${cfg.dataPath} 0700 root root -"
    ];

    systemd.services."docker-container-${containerName}" = {
      description = "RustDesk Server Containers";
      after = ["docker.service"];
      requires = ["docker.service"];
      wantedBy = ["multi-user.target"];

      preStart = ''
        cp ${./docker-compose.yml} ${containerPath}/docker-compose.yml

        cat > ${containerPath}/.env <<EOF
        DATA_PATH=${cfg.dataPath}
        RELAY_HOST=${cfg.relayHost}
        IMAGE_TAG=${cfg.imageTag}
        ALWAYS_USE_RELAY=${
          if cfg.alwaysUseRelay
          then "Y"
          else "N"
        }
        WATCHTOWER_ENABLE=${lib.boolToString cfg.enableWatchtower}
        EOF
      '';

      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        WorkingDirectory = containerPath;
        ExecStart = "${pkgs.docker-compose}/bin/docker-compose up -d --wait --wait-timeout 180";
        ExecStop = "${pkgs.docker-compose}/bin/docker-compose down";
        ExecReload = "${pkgs.docker-compose}/bin/docker-compose restart";
      };
    };

    # 21115 NAT test, 21116 ID server (TCP+UDP), 21117 relay,
    # 21118/21119 web client (unused; opened only for completeness)
    networking.firewall = {
      allowedTCPPorts = [21115 21116 21117];
      allowedUDPPorts = [21116];
    };
  };
}
