# Alloy: the log agent. Reads journald (which also holds Docker container
# logs on hosts using the journald log driver) and pushes to the central Loki.
# The .alloy fragments in shared/alloy are shared with the pyinfra module
# modules/linux/services/alloy.py, so NixOS and Debian hosts label alike.
{
  config,
  lib,
  ...
}: let
  logging = config.modules.nixos.services.logging;
  cfg = logging.alloy;
  fragments = ../../../../shared/alloy;
  traefikMount = "/run/alloy/traefik-logs";
in {
  options.modules.nixos.services.logging.alloy = {
    enable = lib.mkEnableOption "the Alloy log agent (journald to the central Loki)";

    traefikAccessLog = {
      enable = lib.mkEnableOption "shipping Traefik's access log, labelled source=\"traefik-access\"";

      directory = lib.mkOption {
        type = lib.types.str;
        default = "/var/lib/docker/volumes/traefik_traefik-logs/_data";
        description = "Host directory holding Traefik's access.log (the traefik_traefik-logs volume).";
      };
    };
  };

  config = lib.mkIf cfg.enable (lib.mkMerge [
    {
      services.alloy = {
        enable = true;
        extraFlags = ["--disable-reporting"];
      };

      environment.etc = {
        "alloy/write.alloy".text = ''
          loki.write "central" {
            endpoint {
              url = "${logging.lokiUrl}/loki/api/v1/push"
            }
          }
        '';
        "alloy/journal.alloy".source = "${fragments}/journal.alloy";
      };

      modules.nixos.docker.healthCheck = lib.mkIf config.modules.nixos.docker.healthCheck.enable {
        afterUnits = ["alloy.service"];
        httpChecks = [
          {
            name = "Alloy agent";
            url = "http://127.0.0.1:12345/-/ready";
          }
        ];
      };
    }

    (lib.mkIf cfg.traefikAccessLog.enable {
      environment.etc."alloy/traefik-access.alloy".source = "${fragments}/traefik-access.alloy";
      # /var/lib/docker is root-only, so Alloy's dynamic user cannot reach the
      # volume. systemd mounts it read-only before dropping privileges.
      # The leading "-" lets Alloy start before the volume exists.
      systemd.services.alloy.serviceConfig.BindReadOnlyPaths = [
        "-${cfg.traefikAccessLog.directory}:${traefikMount}"
      ];
    })
  ]);
}
