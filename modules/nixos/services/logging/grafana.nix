# Grafana: the UI on the central Loki, with alert rules provisioned from
# files and a Gotify contact point. Everything here is read-only in the UI.
#
# Secrets (sops, modules/nixos/security/sops/common.yaml):
#   services/grafana/admin_password   login for user "admin"
#   services/grafana/secret_key       signs data source secrets; never rotate
#   services/grafana/gotify_token     Gotify application token for alerts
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

  # One instant query per host: absent_over_time returns {host="<name>"}
  # when that host sent nothing for 30 minutes.
  hostSilentRule = (pkgs.formats.yaml {}).generate "host-silent.yaml" {
    apiVersion = 1;
    groups = [
      {
        orgId = 1;
        name = "log-hosts";
        folder = "Logging";
        interval = "5m";
        rules = [
          {
            uid = "logs-host-silent";
            title = "Host silent for 30 minutes";
            condition = "C";
            data = [
              {
                refId = "A";
                queryType = "instant";
                relativeTimeRange = {
                  from = 1800;
                  to = 0;
                };
                datasourceUid = "loki";
                model = {
                  refId = "A";
                  editorMode = "code";
                  queryType = "instant";
                  expr =
                    lib.concatMapStringsSep " or "
                    (host: ''absent_over_time({host="${host}"}[30m])'')
                    cfg.expectedHosts;
                };
              }
              {
                refId = "C";
                datasourceUid = "__expr__";
                model = {
                  refId = "C";
                  type = "threshold";
                  expression = "A";
                  conditions = [
                    {
                      evaluator = {
                        type = "gt";
                        params = [0];
                      };
                    }
                  ];
                };
              }
            ];
            noDataState = "OK";
            execErrState = "Error";
            for = "0s";
            labels.severity = "critical";
            annotations.summary = "{{ $labels.host }} has sent no logs for 30 minutes";
          }
        ];
      }
    ];
  };

  rulesDir = pkgs.linkFarm "grafana-log-rules" [
    {
      name = "log-rules.yaml";
      path = ./alerts/log-rules.yaml;
    }
    {
      name = "host-silent.yaml";
      path = hostSilentRule;
    }
  ];
in {
  options.modules.nixos.services.logging.grafana = {
    enable = lib.mkEnableOption "Grafana on the central Loki, with log alerts to Gotify";

    listenAddress = lib.mkOption {
      type = lib.types.str;
      example = "192.168.1.110";
      description = "LAN address Grafana listens on. Rinoa's Traefik proxies to it.";
    };

    extraSources = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [];
      example = ["172.16.0.0/12"];
      description = "More IPv4 networks allowed to reach Grafana, such as the Docker networks when Traefik runs on this host.";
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

    gotifyUrl = lib.mkOption {
      type = lib.types.str;
      example = "http://192.168.1.185:8070";
      description = "Gotify base URL. Alerts POST to <url>/message with the token as a Bearer header.";
    };

    expectedHosts = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [];
      example = ["vincent" "rinoa" "aerith"];
      description = ''
        Hosts that must keep sending logs. Each one alerts after 30 minutes of
        silence. Add a host only after its agent is deployed.
      '';
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [
      {
        assertion = cfg.expectedHosts != [];
        message = "modules.nixos.services.logging.grafana.expectedHosts must list at least one host.";
      }
    ];

    sops.secrets = {
      "services/grafana/admin_password" = grafanaSecret;
      "services/grafana/secret_key" = grafanaSecret;
      "services/grafana/gotify_token" = grafanaSecret;
    };

    # Grafana expands $GOTIFY_TOKEN in the contact point at provisioning time.
    sops.templates."grafana-alerting.env" = {
      content = ''
        GOTIFY_TOKEN=${config.sops.placeholder."services/grafana/gotify_token"}
      '';
      owner = "grafana";
      mode = "0400";
      restartUnits = ["grafana.service"];
    };

    systemd.services.grafana = {
      serviceConfig.EnvironmentFile = config.sops.templates."grafana-alerting.env".path;
      after = ["loki.service"];
    };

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
              # Same host as Loki: read over loopback. The LAN port takes pushes only.
              url =
                if logging.loki.enable
                then "http://127.0.0.1:${toString logging.loki.internalPort}"
                else logging.lokiUrl;
              isDefault = true;
              editable = false;
              jsonData = {
                maxLines = 1000;
                timeout = 120;
              };
            }
          ];
        };

        alerting = {
          rules.path = rulesDir;

          contactPoints.settings = {
            apiVersion = 1;
            contactPoints = [
              {
                orgId = 1;
                name = "gotify";
                receivers = [
                  {
                    uid = "gotify-webhook";
                    type = "webhook";
                    disableResolveMessage = false;
                    # Gotify reads "title" and "message" from Grafana's
                    # default webhook body and ignores the other fields.
                    settings = {
                      url = "${cfg.gotifyUrl}/message";
                      httpMethod = "POST";
                      authorization_scheme = "Bearer";
                      authorization_credentials = "$GOTIFY_TOKEN";
                      maxAlerts = "10";
                    };
                  }
                ];
              }
            ];
          };

          policies.settings = {
            apiVersion = 1;
            policies = [
              {
                orgId = 1;
                receiver = "gotify";
                group_by = ["grafana_folder" "alertname" "host"];
                group_wait = "30s";
                group_interval = "5m";
                repeat_interval = "12h";
              }
            ];
          };
        };
      };
    };

    networking.firewall = firewall.allowFrom config {
      proto = "tcp";
      inherit (cfg) port;
      sources = logging.lanSources ++ cfg.extraSources;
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
