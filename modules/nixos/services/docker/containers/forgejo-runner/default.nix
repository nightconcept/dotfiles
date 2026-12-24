# Forgejo Runner Container Module
# Manages Forgejo Actions runners in Docker containers with privileged mode for ISO building
{
  config,
  lib,
  pkgs,
  ...
}: let
  cfg = config.modules.nixos.docker.containers.forgejo-runner;
  containerName = "forgejo-runners";
  containerPath = "/var/lib/docker-containers/${containerName}";
  # One cache server shared by every runner replica, so a job gets the cache
  # whichever runner picks it up (each runner's built-in server only saw its
  # own jobs). The runners' cache proxies reach it over runner-network.
  cachePort = 4001;

  # Where forgejo-dind keeps images and job containers: a host folder when
  # dindDataDir is set, else a named volume. create_host_path is off so a missing
  # disk stops the container instead of filling the root disk.
  dindVolume =
    if cfg.dindDataDir != null
    then "      - type: bind\n        source: ${cfg.dindDataDir}\n        target: /var/lib/docker\n        bind:\n          create_host_path: false"
    else "      - forgejo-dind-data:/var/lib/docker";

  # Compose keys for forgejo-dind's limits, indented as service keys.
  limits = cfg.dindLimits;
  blkioEntries = key: devices: render:
    lib.optionalString (devices != {}) (
      "      ${key}:\n"
      + lib.concatStrings (lib.mapAttrsToList (path: rate: "        - path: ${path}\n          rate: ${render rate}\n") devices)
    );
  dindLimitLines =
    lib.optionalString (limits.cpus != null) "    cpus: '${limits.cpus}'\n"
    + lib.optionalString (limits.cpuShares != null) "    cpu_shares: ${toString limits.cpuShares}\n"
    + lib.optionalString (limits.memory != null) "    mem_limit: ${limits.memory}\n    memswap_limit: ${limits.memory}\n"
    + lib.optionalString (limits.deviceWriteBps != {} || limits.deviceWriteIops != {}) (
      "    blkio_config:\n"
      + blkioEntries "device_write_bps" limits.deviceWriteBps (rate: "'${rate}'")
      + blkioEntries "device_write_iops" limits.deviceWriteIops toString
    );
  # Labels go in config.yml as well as in the registration: the daemon declares
  # them to Forgejo on every start, so a label change needs no re-registration.
  configLabels = lib.concatMapStringsSep "\n" (l: "    - \"${l}\"") cfg.labels;

  # A reboot or a cancelled job leaves its container behind (one held 7 GB).
  # Jobs time out after 3 h, so a container that is not running and is older
  # than that belongs to no job. Only its own volumes go with it: a general
  # volume prune could take one from a job that is just starting.
  removeDeadJobs = pkgs.writeShellApplication {
    name = "forgejo-dind-remove-dead-jobs";
    runtimeInputs = with pkgs; [coreutils docker];
    text = ''
      dind() { docker exec forgejo-dind docker --host tcp://127.0.0.1:2375 "$@"; }

      cutoff=$(date -d '3 hours ago' +%s)
      ids=$(dind ps --all --quiet --no-trunc --filter status=exited --filter status=created --filter status=dead)
      for id in $ids; do
        # A job that ends now removes its own container.
        info=$(dind inspect --format '{{.Created}}{{range .Mounts}}{{if eq .Type "volume"}} {{.Name}}{{end}}{{end}}' "$id") || continue
        read -r created volumes <<<"$info"
        (( $(date -d "$created" +%s) < cutoff )) || continue
        dind rm "$id" || continue
        for volume in $volumes; do
          dind volume rm "$volume" || echo "kept volume $volume" >&2
        done
      done
    '';
  };
in {
  options.modules.nixos.docker.containers.forgejo-runner = {
    enable = lib.mkEnableOption "Forgejo Actions runners";

    image = lib.mkOption {
      type = lib.types.str;
      # Pinned. CI containers are not on Watchtower: on 2026-12-10 it tried to
      # replace a wedged dind under the runners. Bump the tags by hand.
      default = "code.forgejo.org/forgejo/runner:13.3.0";
      description = "Docker image to use for Forgejo runners";
    };

    dindImage = lib.mkOption {
      type = lib.types.str;
      default = "docker:29.10.1-dind";
      description = "Docker-in-Docker image that runs the job containers";
    };

    capacity = lib.mkOption {
      type = lib.types.ints.positive;
      default = 1;
      description = "Concurrent jobs per runner replica. Total slots = replicas x capacity.";
    };

    replicas = lib.mkOption {
      type = lib.types.int;
      default = 3;
      description = "Number of concurrent Forgejo runners";
    };

    instanceUrl = lib.mkOption {
      type = lib.types.str;
      # The LAN name: runners poll every few seconds, and through Cloudflare they
      # would all arrive as the home WAN address, which CrowdSec could ban.
      default = "https://forge.local.solivan.dev";
      description = "URL of your Forgejo instance";
      example = "https://forge.solivan.dev";
    };

    runnerName = lib.mkOption {
      type = lib.types.str;
      default = "${config.networking.hostName}-runner";
      description = "Base name for the Forgejo runners";
    };

    labels = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = ["ubuntu-latest:docker://ubuntu:22.04" "docker:host" "linux" "amd64"];
      description = "Labels for the Forgejo runners";
    };

    tokenFile = lib.mkOption {
      type = lib.types.path;
      default = "/run/secrets/forgejo_runner_token";
      description = "Path to file containing Forgejo registration token";
    };

    environment = lib.mkOption {
      type = lib.types.attrsOf lib.types.str;
      default = {};
      description = "Additional environment variables for runners";
    };

    enablePrivileged = lib.mkOption {
      type = lib.types.bool;
      default = true;
      description = "Enable privileged mode for containers (required for ISO building with mkarchiso)";
    };

    dindDataDir = lib.mkOption {
      type = lib.types.nullOr lib.types.str;
      default = null;
      example = "/srv/ci/dind";
      description = "Host folder for forgejo-dind's Docker data, on a disk of its own. The service needs that disk mounted. Null keeps the data in a named volume.";
    };

    minFreeGiB = lib.mkOption {
      type = lib.types.ints.positive;
      default = 30;
      description = "Below this much free space for forgejo-dind, clean up at once instead of waiting for the next scheduled prune.";
    };

    # Every CI job runs inside forgejo-dind, so these cap CI as a whole and
    # leave room for the host's other services. Unset means no limit.
    dindLimits = {
      cpus = lib.mkOption {
        type = lib.types.nullOr lib.types.str;
        default = null;
        description = "Most CPUs forgejo-dind may use (compose cpus)";
        example = "8";
      };

      cpuShares = lib.mkOption {
        type = lib.types.nullOr lib.types.int;
        default = null;
        description = "Relative CPU weight under contention (compose cpu_shares; cgroup v2 maps it to cpu.weight, 256 to about 10 and 1024 to about 40, while an unset container has 100)";
        example = 256;
      };

      memory = lib.mkOption {
        type = lib.types.nullOr lib.types.str;
        default = null;
        description = "Memory cap for forgejo-dind, set as both mem_limit and memswap_limit so it cannot swap past it";
        example = "18g";
      };

      deviceWriteBps = lib.mkOption {
        type = lib.types.attrsOf lib.types.str;
        default = {};
        description = "Write bandwidth cap per host block device (blkio_config.device_write_bps)";
        example = {"/dev/sda" = "100mb";};
      };

      deviceWriteIops = lib.mkOption {
        type = lib.types.attrsOf lib.types.int;
        default = {};
        description = "Write IOPS cap per host block device (blkio_config.device_write_iops)";
        example = {"/dev/sda" = 2000;};
      };
    };
  };

  config = lib.mkIf cfg.enable {
    # Ensure Docker is enabled
    virtualisation.docker.enable = true;

    # Create required directories with proper permissions
    systemd.tmpfiles.rules = [
      "d ${containerPath} 0755 root root -"
    ];

    # Forgejo Runners Service
    systemd.services."docker-container-${containerName}" = {
      description = "Forgejo Actions Runners";
      after = ["docker.service" "network.target"];
      requires = ["docker.service"];
      wantedBy = ["multi-user.target"];
      unitConfig = lib.mkIf (cfg.dindDataDir != null) {
        RequiresMountsFor = [cfg.dindDataDir];
      };

      preStart = ''
        ${lib.optionalString (cfg.dindDataDir != null) "mkdir -p ${cfg.dindDataDir}"}
        # Generate config.yml with privileged mode enabled
        mkdir -p ${containerPath}/config
        cat > ${containerPath}/config/config.yml <<'EOF'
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
        ${configLabels}

        cache:
          enabled: true
          dir: ""
          host: ""
          port: 0
          external_server: "http://forgejo-cache:${toString cachePort}/"
          secret_url: "file:/data/cache-secret"

        container:
          network: ""
          privileged: ${
          if cfg.enablePrivileged
          then "true"
          else "false"
        }
          options: ""
          workdir_parent: ""
          valid_volumes: []
          docker_host: ""
          force_pull: true

        host:
          workdir_parent: ""
        EOF

        # Shared secret between the runners' cache proxies and the cache server
        if [ ! -s ${containerPath}/cache-secret ]; then
          (umask 077; ${pkgs.openssl}/bin/openssl rand -hex 32 > ${containerPath}/cache-secret)
        fi

        # Generate docker-compose.yml
        cat > ${containerPath}/docker-compose.yml <<'EOF'
        services:
          docker-in-docker:
            image: ${cfg.dindImage}
            container_name: forgejo-dind
            privileged: true
            command: ['dockerd', '-H', 'tcp://0.0.0.0:2375', '--tls=false']
            restart: unless-stopped
        ${dindLimitLines}
            healthcheck:
              test: ['CMD', 'docker', '--host', 'tcp://127.0.0.1:2375', 'info']
              interval: 30s
              timeout: 10s
              retries: 3
              start_period: 30s
            # Named so recreating the container reuses the image cache instead
            # of orphaning a new anonymous /var/lib/docker volume each time.
            volumes:
        ${dindVolume}
            networks:
              - runner-network

          forgejo-cache:
            image: ${cfg.image}
            container_name: forgejo-cache
            restart: unless-stopped
            user: "0:0"
            volumes:
              - forgejo-cache-data:/cache
              - ${containerPath}/config/config.yml:/data/config.yml:ro
              - ${containerPath}/cache-secret:/data/cache-secret:ro
            command: ['forgejo-runner', 'cache-server', '--config', '/data/config.yml', '--dir', '/cache', '--host', '0.0.0.0', '--port', '${toString cachePort}']
            networks:
              - runner-network

        ${lib.concatStringsSep "\n" (lib.genList (i: let
            runnerNum = i + 1;
          in ''
              forgejo-runner-${toString runnerNum}:
                image: ${cfg.image}
                container_name: forgejo-runner-${toString runnerNum}
                restart: unless-stopped
                depends_on:
                  - docker-in-docker
                  - forgejo-cache
                environment:
                  DOCKER_HOST: 'tcp://docker-in-docker:2375'
                  FORGEJO_INSTANCE_URL: '${cfg.instanceUrl}'
                  FORGEJO_RUNNER_NAME: '${cfg.runnerName}-${toString runnerNum}'
                  FORGEJO_RUNNER_LABELS: '${lib.concatStringsSep "," cfg.labels}'
            ${lib.concatStringsSep "\n" (lib.mapAttrsToList (name: value: "      ${name}: '${value}'") cfg.environment)}
                env_file:
                  - ${containerPath}/.env
                volumes:
                  - forgejo-runner-data-${toString runnerNum}:/data
                  - ${containerPath}/config/config.yml:/data/config.yml:ro
                  - ${containerPath}/cache-secret:/data/cache-secret:ro
                networks:
                  - runner-network
                user: "0:0"
                command:
                  - sh
                  - -c
                  - |
                    cd /data
                    # Keep an existing registration pointed at instanceUrl.
                    if [ -f .runner ]; then
                      sed -i -E 's#"address": *"[^"]*"#"address": "${cfg.instanceUrl}"#' .runner
                    fi
                    if [ ! -f .runner ]; then
                      sleep 5
                      echo "Registering runner: ${cfg.runnerName}-${toString runnerNum}"
                      forgejo-runner register --no-interactive \
                        --instance "${cfg.instanceUrl}" \
                        --token "''${FORGEJO_RUNNER_REGISTRATION_TOKEN}" \
                        --name "${cfg.runnerName}-${toString runnerNum}" \
                        --labels "${lib.concatStringsSep "," cfg.labels}"
                    fi
                    forgejo-runner daemon --config /data/config.yml
          '')
          cfg.replicas)}

        volumes:
        ${lib.optionalString (cfg.dindDataDir == null) "  forgejo-dind-data:"}
          forgejo-cache-data:
        ${lib.concatStringsSep "\n" (lib.genList (i: "  forgejo-runner-data-${toString (i + 1)}:") cfg.replicas)}

        networks:
          runner-network:
            driver: bridge
        EOF

        # Generate .env file with registration token
        echo "FORGEJO_RUNNER_REGISTRATION_TOKEN=$(cat ${cfg.tokenFile})" > ${containerPath}/.env
      '';

      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        WorkingDirectory = containerPath;
        ExecStart = "${pkgs.docker-compose}/bin/docker-compose up -d --wait --wait-timeout 180";
        ExecStop = "${pkgs.docker-compose}/bin/docker-compose down";
        Restart = "on-failure";
      };
    };

    # CI jobs pull images and leave job volumes in dind on every run; drop images
    # unused for three days and every volume no job container still uses. Every six
    # hours: on 2026-12-23 one busy day of Ember's CI filled Vincent's disk.
    systemd.services.forgejo-dind-prune = let
      dind = "${pkgs.docker}/bin/docker exec forgejo-dind docker --host tcp://127.0.0.1:2375";
    in {
      description = "Prune unused images and volumes from the Forgejo docker-in-docker cache";
      after = ["docker-container-forgejo-runners.service"];
      serviceConfig = {
        Type = "oneshot";
        ExecStart = [
          "${dind} system prune --all --force --filter until=72h"
          "${dind} volume prune --all --force"
        ];
      };
    };

    # Between those runs, clean up as soon as space runs low. Containers and
    # images younger than two hours stay: a job may be about to use them.
    systemd.services.forgejo-dind-low-space = {
      description = "Prune the Forgejo docker-in-docker cache when its disk runs low";
      after = ["docker-container-forgejo-runners.service"];
      path = [pkgs.coreutils pkgs.docker];
      serviceConfig.Type = "oneshot";
      script = ''
        dir=${
          if cfg.dindDataDir != null
          then cfg.dindDataDir
          else "/var/lib/docker"
        }
        free=$(df --output=avail -BG "$dir" | tail -1 | tr -dc 0-9)
        [ "$free" -lt ${toString cfg.minFreeGiB} ] || exit 0
        echo "$free GiB free, under ${toString cfg.minFreeGiB}: pruning"
        dind="docker exec forgejo-dind docker --host tcp://127.0.0.1:2375"
        $dind system prune --all --force --filter until=2h
        $dind volume prune --all --force
      '';
    };

    systemd.timers.forgejo-dind-low-space = {
      wantedBy = ["timers.target"];
      timerConfig = {
        OnBootSec = "10min";
        OnUnitActiveSec = "10min";
      };
    };

    systemd.services.forgejo-dind-remove-dead-jobs = {
      description = "Remove the containers of dead CI jobs from the Forgejo docker-in-docker";
      after = ["docker-container-forgejo-runners.service"];
      serviceConfig = {
        Type = "oneshot";
        ExecStart = lib.getExe removeDeadJobs;
      };
    };

    systemd.timers.forgejo-dind-remove-dead-jobs = {
      wantedBy = ["timers.target"];
      timerConfig.OnCalendar = "hourly";
    };

    systemd.timers.forgejo-dind-prune = {
      wantedBy = ["timers.target"];
      timerConfig = {
        OnCalendar = "00/6:00";
        Persistent = true;
      };
    };
  };
}
