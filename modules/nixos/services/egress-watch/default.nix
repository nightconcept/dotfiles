# Per-container "new outbound destination" watch.
#
# Falco (modern eBPF probe, container plugin) reports every outbound connect made
# inside a container. egress_baseline.py tails that output. In learn mode it records
# each new (image repository, destination) pair; in enforce mode it reports pairs the
# allowlist does not cover, once a day each, to a JSON events file (read by the
# security-stack Wazuh agent where one runs) and to Gotify.
# Runbook: docs/security.md#egress-watch.
{
  config,
  lib,
  pkgs,
  ...
}: let
  cfg = config.modules.nixos.services.egressWatch;
  securityStack = config.modules.nixos.docker.containers.security-stack;
  enforce = cfg.mode == "enforce";
  python = pkgs.python3;
  falcoLog = "/var/log/falco/egress.json";
  eventsFile = "/var/log/egress-watch/events.json";
  stateFile = "/var/lib/egress-watch/state.json";

  runtimeFiles = [
    "egress_baseline.py"
    "test_egress_baseline.py"
    "allowlist-common.toml"
    "falco_egress_rules.yaml"
  ];
  # The unit tests run in the build, so a broken script never reaches a host.
  runtimePackage = pkgs.runCommand "egress-watch-runtime" {} ''
    mkdir -p "$out"
    ${lib.concatMapStringsSep "\n" (name: "cp ${./. + "/${name}"} \"$out/${name}\"") runtimeFiles}
    PYTHONDONTWRITEBYTECODE=1 ${python}/bin/python -m unittest discover -s "$out" -p 'test_*.py'
  '';

  settings = pkgs.writeText "egress-watch-settings.json" (builtins.toJSON {
    inherit (cfg) mode gotifyUrl;
    hostname = config.networking.hostName;
    inherit falcoLog stateFile eventsFile;
    allowlists =
      ["${cfg.package}/allowlist-common.toml"]
      ++ lib.optional (cfg.allowlistFile != null) "${cfg.allowlistFile}";
    gotifyTokenFile =
      if enforce
      then cfg.gotifyTokenFile
      else null;
  });

  exportCommand = pkgs.writeShellScriptBin "egress-watch-export" ''
    exec ${python}/bin/python ${cfg.package}/egress_baseline.py export ${settings} "$@"
  '';
in {
  options.modules.nixos.services.egressWatch = {
    enable = lib.mkEnableOption "Falco-based per-container outbound destination watch";

    package = lib.mkOption {
      type = lib.types.package;
      default = runtimePackage;
      readOnly = true;
      description = "Checked baseline script, shared allowlist and Falco rules.";
    };

    mode = lib.mkOption {
      type = lib.types.enum ["learn" "enforce"];
      default = "learn";
      description = ''
        learn: record new (image, destination) pairs for `egress-watch-export`.
        enforce: report pairs outside the allowlist to the events file and Gotify.
      '';
    };

    allowlistFile = lib.mkOption {
      type = lib.types.nullOr lib.types.path;
      default = null;
      example = lib.literalExpression "./egress-allowlist.toml";
      description = "Host allowlist, merged with the module's allowlist-common.toml.";
    };

    gotifyUrl = lib.mkOption {
      type = lib.types.str;
      default = "http://192.168.1.185:8070";
      description = "Gotify server for enforce-mode reports.";
    };

    gotifyTokenFile = lib.mkOption {
      type = lib.types.str;
      default = "/run/secrets/egress-watch-gotify-token";
      description = "Runtime Gotify application token file; never copied into the Nix store.";
    };
  };

  config = lib.mkIf cfg.enable {
    assertions = [
      {
        assertion = !enforce || config.modules.nixos.security.sops.enable;
        message = "egress-watch enforce mode needs SOPS for its Gotify token";
      }
    ];

    # Declared only when enforcing, so learn mode needs no secret on the host.
    sops.secrets.egress-watch-gotify-token = lib.mkIf enforce {
      sopsFile = ../../security/sops/suricata.yaml;
      key = "gotify_token";
      mode = "0400";
    };

    services.falco = {
      enable = true;
      settings = {
        # Only the egress rule: Falco's stock rules are broad and noisy on Docker hosts.
        rules_files = lib.mkForce ["${cfg.package}/falco_egress_rules.yaml"];
        priority = "notice";
        json_output = true;
        json_include_output_property = false;
        json_include_tags_property = true;
        # One line per connect would flood the journal; Falco's own log stays there.
        stdout_output.enabled = false;
        file_output = {
          enabled = true;
          keep_alive = true;
          filename = falcoLog;
        };
      };
    };

    systemd.services.falco.serviceConfig = {
      MemoryHigh = "384M";
      MemoryMax = "512M";
      CPUQuota = "50%";
      CPUWeight = 50;
      TasksMax = 64;
    };

    systemd.services.egress-watch = {
      description = "Per-container outbound destination watch (${cfg.mode})";
      wantedBy = ["multi-user.target"];
      after = ["falco.service" "network-online.target"] ++ lib.optional enforce "sops-install-secrets.service";
      wants = ["falco.service" "network-online.target"];
      requires = lib.optional enforce "sops-install-secrets.service";
      serviceConfig = {
        ExecStart = "${python}/bin/python -u ${cfg.package}/egress_baseline.py run ${settings}";
        Restart = "on-failure";
        RestartSec = "10s";
        StateDirectory = "egress-watch";
        StateDirectoryMode = "0700";
        # Readable by the Wazuh agent container and by jq without sudo.
        LogsDirectory = "egress-watch";
        LogsDirectoryMode = "0755";
        UMask = "0022";
        # It truncates Falco's output file once it has read it.
        ReadWritePaths = ["-/var/log/falco"];

        MemoryHigh = "192M";
        MemoryMax = "256M";
        CPUQuota = "25%";
        Nice = 10;
        TasksMax = 16;

        CapabilityBoundingSet = "";
        NoNewPrivileges = true;
        ProtectSystem = "strict";
        ProtectHome = true;
        PrivateTmp = true;
        PrivateDevices = true;
        ProtectKernelTunables = true;
        ProtectKernelModules = true;
        ProtectControlGroups = true;
        ProtectClock = true;
        ProtectHostname = true;
        RestrictNamespaces = true;
        RestrictRealtime = true;
        RestrictSUIDSGID = true;
        LockPersonality = true;
        SystemCallArchitectures = "native";
        RestrictAddressFamilies = ["AF_INET" "AF_INET6" "AF_UNIX"];
      };
    };

    # Where a security-stack Wazuh agent or manager runs, it forwards these events.
    modules.nixos.docker.containers.security-stack.jsonLogFiles =
      lib.mkIf securityStack.enable [eventsFile];

    environment.systemPackages = [exportCommand];
  };
}
