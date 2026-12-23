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
  firewall = import ./lib.nix {inherit lib;};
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

    ucgSyslog = {
      enable = lib.mkEnableOption "a syslog listener for the UniFi gateway, labelled source=\"ucg-firewall\"";

      listenAddress = lib.mkOption {
        type = lib.types.str;
        example = "192.168.1.185";
        description = "Address the UDP syslog listener binds to.";
      };

      port = lib.mkOption {
        type = lib.types.port;
        default = 514;
        description = "UDP port for syslog. Ports below 1024 get CAP_NET_BIND_SERVICE.";
      };

      gatewayAddress = lib.mkOption {
        type = lib.types.str;
        default = "192.168.1.1";
        description = "The only source the firewall admits to the syslog port.";
      };
    };
  };

  config = lib.mkIf cfg.enable (lib.mkMerge [
    {
      services.alloy = {
        enable = true;
        # The UniFi gateway sends CEF lines with no syslog priority header, which only
        # the experimental "raw" listener format accepts.
        extraFlags =
          ["--disable-reporting"]
          ++ lib.optional cfg.ucgSyslog.enable "--stability.level=experimental";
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

    (lib.mkIf cfg.ucgSyslog.enable {
      environment.etc."alloy/syslog-ucg.alloy".text = ''
        // Syslog and SIEM events from the UniFi gateway, kept as raw CEF lines.
        // Runbook: docs/logging.md.
        loki.source.syslog "ucg" {
          listener {
            address       = "${cfg.ucgSyslog.listenAddress}:${toString cfg.ucgSyslog.port}"
            protocol      = "udp"
            syslog_format = "raw"
            labels        = {
              host   = "ucg",
              source = "ucg-firewall",
            }
          }
          forward_to = [loki.write.central.receiver]
        }
      '';
      systemd.services.alloy.serviceConfig.AmbientCapabilities =
        lib.mkIf (cfg.ucgSyslog.port < 1024) ["CAP_NET_BIND_SERVICE"];
      networking.firewall = firewall.allowFrom config {
        proto = "udp";
        inherit (cfg.ucgSyslog) port;
        sources = [cfg.ucgSyslog.gatewayAddress];
      };
    })
  ]);
}
