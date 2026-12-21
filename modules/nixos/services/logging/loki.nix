# Loki: the central log store. Single binary, filesystem storage, LAN only.
{
  config,
  lib,
  ...
}: let
  logging = config.modules.nixos.services.logging;
  cfg = logging.loki;
  firewall = import ./lib.nix {inherit lib;};
  dataDir = "/var/lib/loki";
in {
  options.modules.nixos.services.logging.loki = {
    enable = lib.mkEnableOption "the central Loki log store";

    listenAddress = lib.mkOption {
      type = lib.types.str;
      example = "192.168.1.185";
      description = "LAN address for Loki's HTTP API. gRPC stays on loopback.";
    };

    port = lib.mkOption {
      type = lib.types.port;
      default = 3100;
      description = "HTTP port for pushes and queries.";
    };

    retentionDays = lib.mkOption {
      type = lib.types.ints.positive;
      default = 30;
      description = "Days of logs to keep. The compactor deletes older chunks.";
    };
  };

  config = lib.mkIf cfg.enable {
    services.loki = {
      enable = true;
      inherit dataDir;
      configuration = {
        auth_enabled = false;

        server = {
          http_listen_address = cfg.listenAddress;
          http_listen_port = cfg.port;
          grpc_listen_address = "127.0.0.1";
          grpc_listen_port = 9095;
          log_level = "warn";
        };

        common = {
          path_prefix = dataDir;
          replication_factor = 1;
          instance_addr = "127.0.0.1";
          ring.kvstore.store = "inmemory";
          storage.filesystem = {
            chunks_directory = "${dataDir}/chunks";
            rules_directory = "${dataDir}/rules";
          };
        };

        schema_config.configs = [
          {
            from = "2026-12-01";
            store = "tsdb";
            object_store = "filesystem";
            schema = "v13";
            index = {
              prefix = "index_";
              period = "24h";
            };
          }
        ];

        limits_config = {
          retention_period = "${toString (cfg.retentionDays * 24)}h";
          # Agents replay up to 12h of journal after an outage.
          reject_old_samples = true;
          reject_old_samples_max_age = "168h";
          # Rinoa sends about 225 MB a day; bursts after an outage are larger.
          ingestion_rate_mb = 8;
          ingestion_burst_size_mb = 32;
          max_label_names_per_series = 10;
          volume_enabled = true;
        };

        # Retention runs in the compactor. Loki has no size-based limit; at
        # about 250 MB a day raw (roughly 25-40 MB stored) 30 days stays far
        # under 10 GiB. Vincent's 85% disk alert covers runaway growth.
        compactor = {
          working_directory = "${dataDir}/compactor";
          compaction_interval = "10m";
          retention_enabled = true;
          retention_delete_delay = "2h";
          retention_delete_worker_count = 50;
          delete_request_store = "filesystem";
        };

        analytics.reporting_enabled = false;
      };
    };

    networking.firewall = firewall.allowFrom config {
      proto = "tcp";
      inherit (cfg) port;
      sources = logging.lanSources;
    };

    modules.nixos.docker.healthCheck = lib.mkIf config.modules.nixos.docker.healthCheck.enable {
      afterUnits = ["loki.service"];
      httpChecks = [
        {
          name = "Loki direct";
          url = "http://${cfg.listenAddress}:${toString cfg.port}/ready";
        }
      ];
    };
  };
}
