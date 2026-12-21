# Forgejo Actions runner for macOS, with Colima for Linux container jobs.
#
# Two launchd user agents:
#   colima        - Lima VM that serves a Docker socket (lighter than Docker Desktop)
#   forgejo-runner - runs the jobs; `:host` labels run natively on macOS,
#                    `:docker://` labels run in containers inside Colima
#
# User agents need a logged-in session (use automatic login on a headless Mac).
# The runner token is NOT managed here: put it in `tokenFile` by hand
# (see docs/forgejo-runner-darwin.md). Never put it in the repo or in a shell command.
{
  config,
  lib,
  pkgs,
  ...
}:
with lib; let
  cfg = config.modules.darwin.forgejoRunner;
  user = config.modules.darwin.core.user;
  home = "/Users/${user}";
  colimaSocket = "${home}/.colima/default/docker.sock";
  binPath = makeBinPath [cfg.package cfg.colima.package pkgs.docker-client pkgs.lima pkgs.coreutils pkgs.gnugrep];

  runnerConfig = pkgs.writeText "forgejo-runner-config.yml" ''
    log:
      level: info

    runner:
      file: .runner
      capacity: ${toString cfg.capacity}
      timeout: 3h
      insecure: false
      fetch_timeout: 5s
      fetch_interval: 2s
      labels:
    ${concatMapStringsSep "\n" (l: "    - \"${l}\"") cfg.labels}

    cache:
      enabled: true

    container:
      network: ""
      privileged: false
      options: ""
      workdir_parent: ""
      valid_volumes: []
      docker_host: ""
      force_pull: false

    host:
      workdir_parent: ""
  '';

  runnerScript = pkgs.writeShellScript "forgejo-runner-start" ''
    set -eu
    # launchd gives a user agent only a minimal PATH. Host jobs need the user's
    # tools (node for actions, git, just, mise), so add the profile paths.
    export PATH="${binPath}:/etc/profiles/per-user/${user}/bin:/run/current-system/sw/bin:/usr/bin:/bin:$PATH"
    mkdir -p "${cfg.stateDir}"
    cd "${cfg.stateDir}"

    if [ ! -s "${cfg.tokenFile}" ]; then
      echo "forgejo-runner: no token at ${cfg.tokenFile}; retrying later" >&2
      exit 1
    fi

    ${optionalString cfg.colima.enable ''
      # Wait up to 2 minutes for Colima's Docker socket so docker labels work.
      for _ in $(seq 1 60); do
        [ -S "${colimaSocket}" ] && break
        sleep 2
      done
      export DOCKER_HOST="unix://${colimaSocket}"
    ''}

    # Forgejo 13+ creates the runner in the web UI, which shows a UUID and a token.
    # The daemon connects with both; the old `register` step is gone.
    exec forgejo-runner daemon --config "${runnerConfig}" \
      --url "${cfg.instanceUrl}" \
      --uuid "${cfg.uuid}" \
      --token-url "file://${cfg.tokenFile}" \
      ${concatMapStringsSep " \\\n      " (l: "--label \"${l}\"") cfg.labels}
  '';

  colimaScript = pkgs.writeShellScript "colima-start" ''
    set -eu
    export PATH="${binPath}:$PATH"
    exec colima start --foreground \
      --vm-type vz --arch aarch64 \
      --cpu ${toString cfg.colima.cpus} \
      --memory ${toString cfg.colima.memoryGiB} \
      --disk ${toString cfg.colima.diskGiB}
  '';
in {
  options.modules.darwin.forgejoRunner = {
    enable = mkEnableOption "Forgejo Actions runner on macOS";

    package = mkOption {
      type = types.package;
      default = pkgs.forgejo-runner;
      description = "Forgejo runner package";
    };

    instanceUrl = mkOption {
      type = types.str;
      default = "https://forge.solivan.dev";
      description = "URL of the Forgejo instance";
    };

    uuid = mkOption {
      type = types.str;
      default = "";
      description = "Runner UUID from the Forgejo admin page (Create new runner). Not secret; the token is.";
    };

    runnerName = mkOption {
      type = types.str;
      default = "${optionalString (config.networking.hostName != null) "${config.networking.hostName}-"}runner";
      description = "Runner name shown in Forgejo";
    };

    labels = mkOption {
      type = types.listOf types.str;
      default =
        [
          "macos-latest:host"
          "macos:host"
          "macos-arm64:host"
          "darwin:host"
          "arm64:host"
        ]
        ++ optional cfg.colima.enable "ubuntu-latest-arm64:docker://ubuntu:24.04";
      defaultText = literalExpression ''[ "macos-latest:host" "macos:host" "macos-arm64:host" "darwin:host" "arm64:host" ] ++ (Colima arm64 Linux label when colima.enable)'';
      description = ''
        Runner labels. `:host` jobs run directly on macOS. `:docker://` jobs run in
        Colima. The Colima label is `ubuntu-latest-arm64`, not `ubuntu-latest`, so
        amd64 Linux jobs never land on the Mac (see docs/forgejo-runners.md).
      '';
    };

    capacity = mkOption {
      type = types.int;
      default = 1;
      description = "Concurrent jobs. Keep low on an 8 GB Mac.";
    };

    tokenFile = mkOption {
      type = types.str;
      default = "${home}/.config/forgejo-runner/token";
      description = "File holding the runner token shown next to the UUID (chmod 600, no trailing newline, created by hand)";
    };

    stateDir = mkOption {
      type = types.str;
      default = "${home}/.local/state/forgejo-runner";
      description = "Working directory; holds the .runner registration file";
    };

    colima = {
      enable = mkOption {
        type = types.bool;
        default = true;
        description = "Run Colima so jobs can use Docker (arm64 Linux containers)";
      };
      package = mkOption {
        type = types.package;
        default = pkgs.colima;
        description = "Colima package";
      };
      cpus = mkOption {
        type = types.int;
        default = 2;
        description = "VM CPUs";
      };
      memoryGiB = mkOption {
        type = types.int;
        default = 4;
        description = "VM memory in GiB";
      };
      diskGiB = mkOption {
        type = types.int;
        default = 40;
        description = "VM disk in GiB (can grow, not shrink)";
      };
    };
  };

  config = mkIf cfg.enable {
    environment.systemPackages =
      [cfg.package]
      ++ optionals cfg.colima.enable [cfg.colima.package pkgs.docker-client pkgs.lima];

    launchd.user.agents.colima = mkIf cfg.colima.enable {
      serviceConfig = {
        ProgramArguments = ["${colimaScript}"];
        RunAtLoad = true;
        KeepAlive = true;
        ThrottleInterval = 30;
        StandardOutPath = "${home}/Library/Logs/colima.log";
        StandardErrorPath = "${home}/Library/Logs/colima.log";
      };
    };

    launchd.user.agents.forgejo-runner = {
      serviceConfig = {
        ProgramArguments = ["${runnerScript}"];
        RunAtLoad = true;
        KeepAlive = true;
        ThrottleInterval = 30;
        StandardOutPath = "${home}/Library/Logs/forgejo-runner.log";
        StandardErrorPath = "${home}/Library/Logs/forgejo-runner.log";
      };
    };
  };
}
