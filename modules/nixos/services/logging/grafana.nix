# Grafana: the UI on the central Loki. The data source is provisioned and
# read-only in the UI.
#
# Secrets (sops, modules/nixos/security/sops/common.yaml):
#   services/grafana/admin_password   login for user "admin"
#   services/grafana/secret_key       signs data source secrets; never rotate
{
  config,
  lib,
  pkgs,
  ...
}: let
  logging = config.modules.nixos.services.logging;
  cfg = logging.grafana;
  firewall = import ./lib.nix {inherit lib;};
  secret = name: config.sops.secrets."services/grafana/${name}".path;

  grafanaSecret = {
    owner = "grafana";
    mode = "0400";
    restartUnits = ["grafana.service"];
  };
in {
  options.modules.nixos.services.logging.grafana = {
    enable = lib.mkEnableOption "Grafana on the central Loki";

    listenAddress = lib.mkOption {
      type = lib.types.str;
      example = "192.168.1.185";
      description = "LAN address Grafana listens on. Rinoa's Traefik proxies to it.";
    };

    port = lib.mkOption {
      type = lib.types.port;
      default = 3000;
      description = "Grafana HTTP port.";
    };

    domain = lib.mkOption {
      type = lib.types.str;
      default = "grafana.local.solivan.dev";
      description = "Public name of the Traefik route, used for links in alerts.";
    };
  };

  config = lib.mkIf cfg.enable {
    sops.secrets = {
      "services/grafana/admin_password" = grafanaSecret;
      "services/grafana/secret_key" = grafanaSecret;
    };

    systemd.services.grafana.after = ["loki.service"];

    services.grafana = {
      enable = true;

      settings = {
        server = {
          http_addr = cfg.listenAddress;
          http_port = cfg.port;
          inherit (cfg) domain;
          root_url = "https://${cfg.domain}/";
          enforce_domain = false;
        };
        security = {
          admin_user = "admin";
          admin_password = "$__file{${secret "admin_password"}}";
          secret_key = "$__file{${secret "secret_key"}}";
          disable_gravatar = true;
        };
        users.allow_sign_up = false;
        auth.disable_login_form = false;
        analytics = {
          reporting_enabled = false;
          check_for_updates = false;
          check_for_plugin_updates = false;
          feedback_links_enabled = false;
        };
        "unified_alerting".enabled = true;
      };

      provision = {
        enable = true;

        datasources.settings = {
          apiVersion = 1;
          prune = true;
          datasources = [
            {
              name = "Loki";
              type = "loki";
              uid = "loki";
              access = "proxy";
              url = logging.lokiUrl;
              isDefault = true;
              editable = false;
              jsonData = {
                maxLines = 1000;
                timeout = 120;
              };
            }
          ];
        };
      };
    };

    networking.firewall = firewall.allowFrom config {
      proto = "tcp";
      inherit (cfg) port;
      sources = logging.lanSources;
    };

    modules.nixos.docker.healthCheck = lib.mkIf config.modules.nixos.docker.healthCheck.enable {
      afterUnits = ["grafana.service"];
      httpChecks = [
        {
          name = "Grafana direct";
          url = "http://${cfg.listenAddress}:${toString cfg.port}/api/health";
        }
      ];
    };
  };
}
