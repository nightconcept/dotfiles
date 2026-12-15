# Sportarr sports PVR container module (https://github.com/Sportarr/Sportarr)
{
  config,
  lib,
  pkgs,
  ...
}: let
  cfg = config.modules.nixos.docker.containers.sportarr;
  containerName = "sportarr";
  containerPath = "/var/lib/docker-containers/${containerName}";
  onTitan = lib.hasPrefix "/mnt/titan" cfg.downloadsPath || lib.hasPrefix "/mnt/titan" cfg.sportsPath;
  units = ["docker.service" "docker-network-proxy.service"] ++ lib.optional onTitan "mnt-titan.mount";
in {
  options.modules.nixos.docker.containers.sportarr = {
    enable = lib.mkEnableOption "Sportarr sports PVR container";

    configPath = lib.mkOption {
      type = lib.types.str;
      default = "/home/danny/docker/sportarr/config";
      description = "Path to Sportarr's configuration and database";
    };

    downloadsPath = lib.mkOption {
      type = lib.types.str;
      default = "/mnt/titan/downloads";
      description = ''
        Download directory, mounted at the same path inside the container so the
        paths Barrett's qBittorrent and SABnzbd report need no remote path mapping.
      '';
    };

    sportsPath = lib.mkOption {
      type = lib.types.str;
      default = "/mnt/titan/Sports";
      description = "Sports library, mounted at /sports";
    };

    port = lib.mkOption {
      type = lib.types.int;
      default = 1867;
      description = "Host port for the web interface";
    };

    uid = lib.mkOption {
      type = lib.types.int;
      default = 1000;
      description = "User ID for Sportarr's files";
    };

    gid = lib.mkOption {
      type = lib.types.int;
      default = 100;
      description = "Group ID for Sportarr's files";
    };

    timezone = lib.mkOption {
      type = lib.types.str;
      default = "America/Los_Angeles";
      description = "Timezone for Sportarr";
    };
  };

  config = lib.mkIf cfg.enable {
    virtualisation.docker.enable = true;

    systemd.tmpfiles.rules = [
      "d ${containerPath} 0755 root root -"
      "d /home/danny/docker/sportarr 0755 danny users -"
      "d ${cfg.configPath} 0755 ${toString cfg.uid} ${toString cfg.gid} -"
    ];

    systemd.services."docker-container-${containerName}" = {
      description = "Sportarr Sports PVR Container";
      after = units;
      requires = units;
      wantedBy = ["multi-user.target"];

      preStart = ''
        ${lib.optionalString onTitan ''
          for dir in "${cfg.downloadsPath}" "${cfg.sportsPath}"; do
            until [ -d "$(dirname "$dir")" ]; do
              echo "Waiting for $(dirname "$dir")"
              sleep 2
            done
          done
        ''}
        mkdir -p "${cfg.sportsPath}"

        cp ${./docker-compose.yml} ${containerPath}/docker-compose.yml
        cat > ${containerPath}/.env <<EOF
        PUID=${toString cfg.uid}
        PGID=${toString cfg.gid}
        TZ=${cfg.timezone}
        CONFIG_PATH=${cfg.configPath}
        DOWNLOADS_PATH=${cfg.downloadsPath}
        SPORTS_PATH=${cfg.sportsPath}
        WEBUI_PORT=${toString cfg.port}
        EOF
      '';

      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        WorkingDirectory = containerPath;
        ExecStart = "${pkgs.docker-compose}/bin/docker-compose up -d --wait --wait-timeout 180";
        ExecStop = "${pkgs.docker-compose}/bin/docker-compose stop";
        ExecReload = "${pkgs.docker-compose}/bin/docker-compose restart";
      };
    };
  };
}
