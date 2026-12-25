# Bazarr subtitle manager, on demand only (docs/docker.md#bazarr-on-aerith).
{
  config,
  lib,
  pkgs,
  ...
}: let
  containers = config.modules.nixos.docker.containers;
  cfg = containers.bazarr;
  containerName = "bazarr";
  containerPath = "/var/lib/docker-containers/${containerName}";
  configYaml = "${cfg.configPath}/config/config.yaml";
  url = "http://127.0.0.1:${toString cfg.port}";
  python = pkgs.python3.withPackages (ps: [ps.pyyaml]);
  compose = "${pkgs.docker-compose}/bin/docker-compose";
  units = ["docker.service" "docker-network-proxy.service" "mnt-titan.mount"];
  arrUnits = ["docker-container-sonarr.service" "docker-container-radarr.service"];

  configure = step:
    lib.escapeShellArgs (
      ["${python}/bin/python3" "${./configure.py}" step "--config" configYaml "--url" url]
      ++ ["--arr" "sonarr" "sonarr" "8989" "${containers.sonarr.configPath}/config.xml"]
      ++ ["--arr" "radarr" "radarr" "7878" "${containers.radarr.configPath}/config.xml"]
    );

  bazarr-get = pkgs.writeShellScriptBin "bazarr-get" ''
    exec ${python}/bin/python3 ${./bazarr_get.py} --url ${url} --config ${configYaml} "$@"
  '';
in {
  options.modules.nixos.docker.containers.bazarr = {
    enable = lib.mkEnableOption "Bazarr subtitle manager container for Sonarr and Radarr";

    configPath = lib.mkOption {
      type = lib.types.str;
      default = "/home/danny/docker/bazarr/config";
      description = "Path to Bazarr's configuration and database";
    };

    port = lib.mkOption {
      type = lib.types.int;
      default = 6767;
      description = "Host port for the web interface";
    };

    uid = lib.mkOption {
      type = lib.types.int;
      default = 1000;
      description = "User ID for Bazarr's files";
    };

    gid = lib.mkOption {
      type = lib.types.int;
      default = 100;
      description = "Group ID for Bazarr's files";
    };

    timezone = lib.mkOption {
      type = lib.types.str;
      default = "America/Los_Angeles";
      description = "Timezone for Bazarr";
    };
  };

  config = lib.mkIf cfg.enable {
    virtualisation.docker.enable = true;
    environment.systemPackages = [bazarr-get];

    systemd.tmpfiles.rules = [
      "d ${containerPath} 0755 root root -"
      "d /home/danny/docker/bazarr 0755 danny users -"
      "d ${cfg.configPath} 0750 ${toString cfg.uid} ${toString cfg.gid} -"
    ];

    systemd.services."docker-container-${containerName}" = {
      description = "Bazarr Subtitle Manager Container";
      after = units ++ arrUnits;
      wants = arrUnits;
      requires = units;
      wantedBy = ["multi-user.target"];

      preStart = ''
        cp ${./docker-compose.yml} ${containerPath}/docker-compose.yml
        cat > ${containerPath}/.env <<EOF
        PUID=${toString cfg.uid}
        PGID=${toString cfg.gid}
        TZ=${cfg.timezone}
        CONFIG_PATH=${cfg.configPath}
        TVSHOWS_PATH=${containers.sonarr.tvShowsPath}
        MOVIES_PATH=${containers.radarr.moviesPath}
        WEBUI_PORT=${toString cfg.port}
        EOF

        # A running Bazarr would overwrite the seeded file with its own copy.
        ${compose} stop
        ${configure "seed"}
        chown -R ${toString cfg.uid}:${toString cfg.gid} ${cfg.configPath}
      '';

      postStart = configure "finish";

      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        WorkingDirectory = containerPath;
        ExecStart = "${compose} up -d --wait --wait-timeout 180";
        ExecStop = "${compose} stop";
        ExecReload = "${compose} restart";
      };
    };
  };
}
