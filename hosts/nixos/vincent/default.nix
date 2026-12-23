# Vincent - CI/CD Runner Host
# Purpose: Container orchestration for GitHub and Forgejo runners
{
  config,
  pkgs,
  lib,
  inputs,
  ...
}: let
  inherit (config.modules.nixos.docker.containers) gotify;
  ping = name: hostname: {
    inherit name hostname;
    type = "ping";
    description = "Direct infrastructure reachability; independent of Traefik and Cloudflare.";
  };
  port = name: hostname: servicePort: {
    inherit name hostname;
    type = "port";
    port = servicePort;
    description = "Direct LAN TCP service check; independent of Cloudflare.";
  };
  http = name: url: {
    inherit name url;
    type = "http";
  };
  ciDisk = "/srv/ci";
in {
  imports = [
    ./hardware-configuration.nix
    ./titan-games.nix
  ];

  # Networking
  modules.nixos.networking.base.hostName = "vincent";

  # Isolated storage network to Mog on Locke vmbr3.
  networking.networkmanager.unmanaged = ["interface-name:ens19"];
  networking.interfaces.ens19 = {
    useDHCP = false;
    ipv4.addresses = [
      {
        address = "10.77.0.40";
        prefixLength = 24;
      }
    ];
  };
  boot.kernel.sysctl = {
    "net.ipv4.conf.ens19.forwarding" = 0;
    "net.ipv6.conf.ens19.disable_ipv6" = 1;
  };

  # Bootloader configuration (override systemd-boot for BIOS/MBR systems)
  modules.nixos.core.bootloader.enable = false;
  boot.loader = {
    systemd-boot.enable = false;
    efi.canTouchEfiVariables = false;
    grub = {
      enable = true;
      # By ID: with a second disk, sda and sdb may swap between boots.
      device = "/dev/disk/by-id/scsi-0QEMU_QEMU_HARDDISK_drive-scsi0";
    };
  };

  # CI's own disk (Proxmox scsi1; docs/forgejo-runners.md, Disk), so a full CI
  # disk cannot stop this host's other services. Formatted on first use. With
  # nofail, vincent still boots without it; only the runners stay down.
  fileSystems.${ciDisk} = {
    device = "/dev/disk/by-id/scsi-0QEMU_QEMU_HARDDISK_drive-scsi1";
    fsType = "ext4";
    autoFormat = true;
    options = ["nofail" "noatime" "x-systemd.device-timeout=15s"];
  };

  # CI writes and deletes tens of GB a day; the daily trim gives the freed blocks
  # back to Locke's thin pool, which promises more than it holds.
  services.fstrim = {
    enable = true;
    interval = "daily";
  };

  # Standard NixOS modules
  modules.nixos = {
    kernel.type = "lts";

    network = {
      networkManager = true;
      mdns = true;
    };

    # Enable SOPS for secrets management
    security.sops.enable = true;
  };

  # System packages for server management. git and uv come from core packages.
  # Node and Go follow shared/dev-builds.toml (node 24, go 1.27) for Vesper work.
  environment.systemPackages = with pkgs; [
    home-manager
    nodejs_24
    go_1_27
    gcc # cgo: the Vesper site tests build with go
    python3 # the Vesper tests run some tools on the system python3
  ];

  # Vesper's tests and scripts name /bin/bash and /usr/bin/python3. envfs serves /bin and
  # /usr/bin from the caller's PATH, as on a plain Linux host.
  services.envfs.enable = true;

  # Run generic Linux binaries for Vesper work: manylinux wheels (torch CPU,
  # poke-engine), uv-managed CPython, and Node or Go prebuilt tools.
  programs.nix-ld = {
    enable = true;
    libraries = with pkgs; [
      stdenv.cc.cc.lib # libstdc++, libgcc_s
      zlib
      zstd
      bzip2
      xz
      openssl
      libffi
      ncurses
      readline
      sqlite
      expat
      util-linux.lib # libuuid
      openblas
      glib
      libxcrypt
    ];
  };

  # Daily check that lib/hosts.toml matches the UCG's DHCP reservations.
  # Off until the `unifi/network_env` secret is in sops common.yaml: sops-nix
  # fails activation for a declared secret it cannot find. See docs/unifi.md.
  modules.nixos.services.lanHostsCheck = {
    enable = false;
    gotifyUrl = "http://${gotify.listenAddress}:${toString gotify.port}";
    gotifyTokenFile = "${gotify.tokenDir}/lan-hosts.token";
  };

  # Log agent to Rinoa's Loki (docs/logging.md). It also takes syslog from the
  # UniFi gateway, which is set to send to this address.
  modules.nixos.services.logging.alloy = {
    enable = true;
    ucgSyslog = {
      enable = true;
      listenAddress = "192.168.1.185";
    };
  };

  # Image scanning (docs/docker.md): the Trivy server for every Docker host,
  # and this host's own nightly scan. Its Gotify token is the local one.
  modules.nixos.services.imageScan = {
    server = {
      enable = true;
      listenAddress = "192.168.1.185";
    };
    scanner = {
      enable = true;
      gotifyUrl = "http://${gotify.listenAddress}:${toString gotify.port}";
      gotifyTokenFile = "${gotify.tokenDir}/image-scan.token";
    };
  };

  # Enable Docker
  modules.nixos.docker.enable = true;

  modules.nixos.docker.healthCheck = {
    enable = true;
    listenAddress = "192.168.1.185";
    expectedContainers = [
      "forgejo-dind"
      "forgejo-cache"
      "forgejo-runner-1"
      "forgejo-runner-2"
      "forgejo-runner-3"
      "gotify"
      "portainer"
      "uptimekuma"
    ];
    httpChecks = [
      {
        name = "Gotify direct";
        url = "http://192.168.1.185:8070/health";
      }
      {
        name = "Portainer direct";
        url = "http://127.0.0.1:9000/api/status";
      }
      {
        name = "Uptime Kuma direct";
        url = "http://192.168.1.185:3001/";
        acceptedStatusCodes = ["200" "302"];
      }
    ];
    afterUnits = [
      "docker-container-forgejo-runners.service"
      "docker-container-gotify.service"
      "docker-container-portainer.service"
      "docker-container-uptimekuma.service"
    ];
  };

  # Forgejo Runners
  # Linux pool of the CI label contract (docs/forgejo-runners.md): 3 replicas x
  # 2 slots. Jobs are short (p50 under a minute); the 6 slots share dindLimits'
  # 8 CPUs, so a burst queues less but cannot take the whole host.
  modules.nixos.docker.containers.forgejo-runner = {
    enable = true;
    replicas = 3;
    capacity = 2;
    labels = [
      "docker"
      "amd64"
      "linux"
      "vincent"
      "ubuntu-latest:docker://ghcr.io/catthehacker/ubuntu:act-22.04"
      "ubuntu-22.04:docker://ghcr.io/catthehacker/ubuntu:act-22.04"
      "ubuntu-24.04:docker://ghcr.io/catthehacker/ubuntu:act-24.04"
    ];
    # From vincent's measured load (Ember's docs/plans/ember-server.md, 5.1):
    # CI pegged all 10 vCPUs and wrote bursts of 141 MB/s. These keep CI from
    # starving the host's steady services and Ember's file and save server.
    # The write caps are provisional: Ember's S7 sizes them under a CI burst.
    dindDataDir = "${ciDisk}/dind";
    dindLimits = {
      cpus = "8";
      cpuShares = 256;
      memory = "18g";
      deviceWriteBps = {${config.fileSystems.${ciDisk}.device} = "100mb";};
      deviceWriteIops = {${config.fileSystems.${ciDisk}.device} = 2000;};
    };
  };

  # Per-container outbound destination watch (docs/security.md#egress-watch).
  # Learning from 2026-12-21. After four weeks: export, review and commit the
  # allowlist, then set mode = "enforce".
  modules.nixos.services.egressWatch = {
    enable = true;
    allowlistFile = ./egress-allowlist.toml;
  };

  # Additional container management
  modules.nixos.docker.containers = {
    security-stack = {
      enable = true;
      role = "central";
      interfaces = ["ens18"];
      sensors = ["rinoa"];
    };
    # Container management
    portainer = {
      enable = true;
      port = 9000;
    };

    # Push notifications for anything that needs hands-on IT work
    gotify = {
      enable = true;
      listenAddress = "192.168.1.185";
      # The account that exists in Gotify's database (the module default is "admin").
      adminUsername = "danny";
      applications = ["uptime-kuma" "watchtower" "hermes-alerts" "flake-updater" "lan-hosts" "grafana-alerts" "image-scan" "fleet-check"];
      diskAlert = {
        enable = true;
        paths = ["/" ciDisk];
      };
    };

    # Auto-update containers labeled com.centurylinklabs.watchtower.enable=true
    watchtower = {
      enable = true;
      schedule = "0 0 4 * * *";
      gotify = {
        host = "gotify:80";
        tokenFile = "${gotify.tokenDir}/watchtower.token";
      };
    };

    uptime-kuma = {
      enable = true;
      listenAddress = "192.168.1.185";
      gotify = {
        url = gotify.internalUrl;
        tokenFile = "${gotify.tokenDir}/uptime-kuma.token";
      };
      monitors = [
        # Host and network reachability. These use direct addresses so a DNS,
        # reverse-proxy, or Cloudflare incident does not collapse every signal.
        (ping "Router" "192.168.1.1")
        (ping "Pi-hole" "192.168.1.101")
        (ping "Rinoa" "192.168.1.110")
        (ping "Terra" "192.168.1.111")
        (ping "Barrett" "192.168.1.112")
        (ping "Aerith" "192.168.1.118")
        (ping "Valefor" "192.168.1.119")
        (ping "Mog" "192.168.1.167")
        # TCP, not ping: Locke stopped answering ICMP on 2026-12-22 while SSH and
        # Proxmox kept working, so a ping monitor reported a false outage.
        (port "Locke" "192.168.1.188" 22)
        (ping "Vincent" "192.168.1.185")

        (port "Pi-hole DNS" "192.168.1.101" 53)
        (port "Rinoa SSH" "192.168.1.110" 22)
        (port "Terra SSH" "192.168.1.111" 22)
        (port "Barrett SSH" "192.168.1.112" 22)
        (port "Aerith SSH" "192.168.1.118" 22)
        (port "Valefor Proxmox" "192.168.1.119" 8006)
        (port "Mog SMB" "192.168.1.167" 445)
        (port "Locke Proxmox" "192.168.1.188" 8006)
        (port "Plex direct" "192.168.1.118" 32400)
        (port "qBittorrent direct" "192.168.1.112" 8112)

        (http "Pi-hole direct" "http://192.168.1.101:8089/admin/")
        ((http "Plex HTTP direct" "http://192.168.1.118:32400/")
          // {
            accepted_statuscodes = ["200-299" "300-399" "401"];
          })
        (http "qBittorrent HTTP direct" "http://192.168.1.112:8112/")
        (http "Terra Calibre Web direct" "http://192.168.1.111:8083/")
        (http "Terra model API direct" "http://192.168.1.111:8080/v1/models")

        # Host-local aggregators inspect expected containers, Docker health,
        # application endpoints, and required mounts on their own host.
        (http "Rinoa container readiness" "http://192.168.1.110:3002/health")
        (http "Vincent container readiness" "http://192.168.1.185:3002/health")
        # Runners polling and no job waiting over 15 min (Forgejo's database).
        (http "Forgejo CI runners and queue" "http://192.168.1.110:3003/health")
        (http "Uptime Kuma direct" "http://192.168.1.185:3001/")
        (http "Gotify direct" "http://192.168.1.185:8070/health")

        # User-facing LAN paths validate local DNS, TLS, Traefik, and the app.
        (http "Traefik dashboard" "https://traefik-dashboard.local.solivan.dev/")
        (http "Portainer" "https://portainer.local.solivan.dev/")
        (http "Gotify routed" "https://gotify.local.solivan.dev/health")
        (http "Vaultwarden LAN" "https://vaultwarden.local.solivan.dev/alive")
        (http "Prowlarr" "https://prowlarr.local.solivan.dev/ping")
        (http "Prowlarr ABB" "https://prowlarr-abb.local.solivan.dev/ping")
        (http "Sonarr" "https://sonarr.local.solivan.dev/ping")
        (http "Sonarr Anime" "https://sonarr-anime.local.solivan.dev/ping")
        (http "Radarr" "https://radarr.local.solivan.dev/ping")
        (http "Sportarr" "https://sportarr.local.solivan.dev/ping")
        (http "Jellyfin LAN" "https://jellyfin.local.solivan.dev/health")
        (http "Audiobookshelf LAN" "https://audiobookshelf.local.solivan.dev/healthcheck")
        (http "Forgejo LAN" "https://forge.local.solivan.dev/api/healthz")
        ((http "Zotero WebDAV LAN" "https://zotero.local.solivan.dev/") // {accepted_statuscodes = ["200" "401"];})
        (http "OpenGist LAN" "https://gist.local.solivan.dev/")
        ((http "Plex routed" "https://plex.local.solivan.dev/") // {accepted_statuscodes = ["200-299" "300-399" "401"];})
        (http "Pi-hole routed" "https://pihole.local.solivan.dev/admin/")
        (http "Actual Budget routed" "https://budget.local.solivan.dev/")
        (http "Paisa Ledger routed" "https://ledger.local.solivan.dev/")
        (http "qBittorrent routed" "https://qbittorrent.local.solivan.dev/")
        (http "Calibre Web" "https://books.local.solivan.dev/")
        (http "Libby converter" "https://converter.local.solivan.dev/")
        (http "Valefor routed" "https://valefor.local.solivan.dev/")
        (http "Locke routed" "https://locke.local.solivan.dev/")
        (http "Mog routed" "https://mog.local.solivan.dev/")
        (http "Router routed" "https://router.local.solivan.dev/")

        # These intentionally include public DNS, Cloudflare, the tunnel,
        # Traefik, TLS, and the application. They are not substitutes for the
        # direct checks above.
        (http "Forgejo public" "https://forge.solivan.dev/api/healthz")
        (http "Vaultwarden public" "https://vaultwarden.solivan.dev/alive")
        (http "Jellyfin public" "https://jellyfin.solivan.dev/health")
        (http "Audiobookshelf public" "https://audiobookshelf.solivan.dev/healthcheck")
        ((http "Zotero WebDAV public" "https://zotero.solivan.dev/") // {accepted_statuscodes = ["200" "401"];})
        (http "OpenGist public" "https://gist.solivan.dev/")
      ];
    };
  };

  # System state version
  system.stateVersion = "24.11";
}
