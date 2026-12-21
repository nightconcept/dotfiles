# Container image scanning with Trivy (runbook: docs/docker.md, "Image scanning").
#
# server: one Trivy server (Vincent) keeps the vulnerability database and
#   updates it itself. Clients need a token, and only LAN hosts reach the port.
# scanner: a nightly timer on each Docker host scans every running container's
#   image from the local daemon in client mode and sends one Gotify message
#   with what is new since the last run (image_scan.py). Terra runs the same
#   script through modules/linux/services/image_scan.py.
#
# Secrets (sops, modules/nixos/security/sops/common.yaml):
#   services/image_scan/trivy_token    shared by the server and every scanner
#   services/image_scan/gotify_token   token of Gotify application image-scan;
#                                      not needed where gotifyTokenFile is set
{
  config,
  lib,
  pkgs,
  ...
}: let
  cfg = config.modules.nixos.services.imageScan;
  firewall = import ../logging/lib.nix {inherit lib;};
  tokenSecret = "services/image_scan/trivy_token";
  gotifySecret = "services/image_scan/gotify_token";
  stateDir = "/var/lib/image-scan";

  ignoreJson = pkgs.writeText "image-scan-ignore.json" (builtins.toJSON cfg.ignore);
  badIgnores =
    lib.filterAttrs (
      _: entry:
        (entry.reason or "") == "" || builtins.match "[0-9]{4}-[0-9]{2}-[0-9]{2}" (entry.expires or "") == null
    )
    cfg.ignore;

  gotifyTokenFile =
    if cfg.scanner.gotifyTokenFile != null
    then cfg.scanner.gotifyTokenFile
    else config.sops.secrets.${gotifySecret}.path;

  scanArgs = lib.escapeShellArgs [
    "--host"
    config.networking.hostName
    "--server"
    cfg.scanner.serverUrl
    "--token-file"
    config.sops.secrets.${tokenSecret}.path
    "--state-dir"
    stateDir
    "--ignore-json"
    "${ignoreJson}"
    "--gotify-url"
    cfg.scanner.gotifyUrl
    "--gotify-token-file"
    gotifyTokenFile
    "--public"
    (lib.concatStringsSep "," cfg.scanner.publicContainers)
    "--escalate-nights"
    (toString cfg.scanner.escalateNights)
  ];
in {
  options.modules.nixos.services.imageScan = {
    package = lib.mkOption {
      type = lib.types.package;
      default = pkgs.trivy;
      description = "Trivy package. Keep server and scanners on the same version.";
    };

    ignore = lib.mkOption {
      type = lib.types.attrsOf (lib.types.attrsOf lib.types.anything);
      default = import ./ignore.nix;
      description = "Ignored vulnerability IDs, each with reason and expires (YYYY-MM-DD).";
    };

    server = {
      enable = lib.mkEnableOption "the central Trivy server";

      listenAddress = lib.mkOption {
        type = lib.types.str;
        example = "192.168.1.185";
        description = "LAN address the Trivy server listens on.";
      };

      port = lib.mkOption {
        type = lib.types.port;
        default = 4954;
        description = "Trivy server port.";
      };

      lanSources = lib.mkOption {
        type = lib.types.listOf lib.types.str;
        default = ["192.168.1.0/24"];
        description = "IPv4 networks allowed to reach the Trivy server through the firewall.";
      };
    };

    scanner = {
      enable = lib.mkEnableOption "the nightly scan of running container images";

      serverUrl = lib.mkOption {
        type = lib.types.str;
        default = "http://192.168.1.185:4954";
        description = "Trivy server URL.";
      };

      gotifyUrl = lib.mkOption {
        type = lib.types.str;
        default = "http://192.168.1.185:8070";
        description = "Gotify base URL.";
      };

      gotifyTokenFile = lib.mkOption {
        type = lib.types.nullOr lib.types.str;
        default = null;
        description = ''
          File holding the Gotify application token. Null reads the sops
          secret services/image_scan/gotify_token. Vincent points this at
          Gotify's own token directory.
        '';
      };

      schedule = lib.mkOption {
        type = lib.types.str;
        default = "*-*-* 05:30:00";
        description = "OnCalendar time: after Watchtower (04:00) and Terra's GPU window (23:00-04:00).";
      };

      publicContainers = lib.mkOption {
        type = lib.types.listOf lib.types.str;
        default = [
          "cloudflare-tunnel"
          "traefik"
          "vaultwarden"
          "forgejo"
          "jellyfin"
          "audiobookshelf"
          "seerr"
          "zotero-webdav"
          "bookorbit"
          "artifacts"
          "git-pages"
          "opengist"
          "obsidian-livesync"
        ];
        description = "Containers reachable from the internet. A fixable CRITICAL in one raises the priority.";
      };

      escalateNights = lib.mkOption {
        type = lib.types.ints.positive;
        default = 3;
        description = "Nights a finding in a Watchtower-managed container must survive before it escalates.";
      };
    };
  };

  config = lib.mkMerge [
    (lib.mkIf (cfg.server.enable || cfg.scanner.enable) {
      assertions = [
        {
          assertion = badIgnores == {};
          message = "image-scan ignore.nix: entries need a reason and expires = \"YYYY-MM-DD\": ${lib.concatStringsSep ", " (lib.attrNames badIgnores)}";
        }
      ];
      sops.secrets.${tokenSecret} = {
        owner = "root";
        mode = "0400";
      };
    })

    (lib.mkIf cfg.server.enable {
      sops.templates."trivy-server.env" = {
        content = ''
          TRIVY_TOKEN=${config.sops.placeholder.${tokenSecret}}
        '';
        owner = "root";
        mode = "0400";
        restartUnits = ["trivy-server.service"];
      };

      # The server downloads the vulnerability database at start and keeps it
      # current by itself. Clients send layer metadata, not images.
      systemd.services.trivy-server = {
        description = "Trivy server (central vulnerability database)";
        wantedBy = ["multi-user.target"];
        after = ["network-online.target"];
        wants = ["network-online.target"];
        serviceConfig = {
          ExecStart = lib.escapeShellArgs [
            (lib.getExe cfg.package)
            "server"
            "--listen"
            "${cfg.server.listenAddress}:${toString cfg.server.port}"
            "--cache-dir"
            "/var/cache/trivy-server"
          ];
          EnvironmentFile = config.sops.templates."trivy-server.env".path;
          DynamicUser = true;
          CacheDirectory = "trivy-server";
          Restart = "on-failure";
          RestartSec = "30s";
          ProtectSystem = "strict";
          ProtectHome = true;
          PrivateTmp = true;
          NoNewPrivileges = true;
        };
      };

      networking.firewall = firewall.allowFrom config {
        proto = "tcp";
        inherit (cfg.server) port;
        sources = cfg.server.lanSources;
      };
    })

    (lib.mkIf cfg.scanner.enable {
      sops.secrets.${gotifySecret} = lib.mkIf (cfg.scanner.gotifyTokenFile == null) {
        owner = "root";
        mode = "0400";
      };

      systemd.services.image-scan = {
        description = "Scan running container images for fixable HIGH and CRITICAL CVEs";
        after = ["docker.service" "network-online.target"] ++ lib.optional cfg.server.enable "trivy-server.service";
        wants = ["network-online.target"];
        requires = ["docker.service"];
        path = [cfg.package config.virtualisation.docker.package];
        serviceConfig = {
          Type = "oneshot";
          ExecStart = "${pkgs.python3}/bin/python3 ${./image_scan.py} ${scanArgs}";
          StateDirectory = "image-scan";
          # Trivy exports each image to a temporary file; keep it off tmpfs.
          PrivateTmp = true;
          Environment = "TMPDIR=/var/tmp";
          Nice = 19;
          IOSchedulingClass = "idle";
          TimeoutStartSec = "3h";
        };
      };

      systemd.timers.image-scan = {
        wantedBy = ["timers.target"];
        timerConfig = {
          OnCalendar = cfg.scanner.schedule;
          RandomizedDelaySec = "10min";
          Persistent = false;
        };
      };
    })
  ];
}
