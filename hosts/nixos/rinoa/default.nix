# Rinoa - Server configuration
{
  config,
  pkgs,
  lib,
  inputs,
  ...
}: let
  containers = config.modules.nixos.docker.containers;
in {
  imports = [
    ./hardware-configuration.nix
    ./dgm-packages.nix
  ];

  # Bootloader configuration (override any systemd-boot settings)
  boot.loader = {
    systemd-boot.enable = lib.mkForce false;
    efi.canTouchEfiVariables = lib.mkForce false;
    grub = {
      enable = true;
      device = "/dev/sda";
    };
  };

  # Swap configuration - 8GB swap file
  swapDevices = [
    {
      device = "/swapfile";
      size = 8192; # 8GB in MB
    }
  ];

  # Networking
  modules.nixos.networking.base.hostName = "rinoa";

  # Standard NixOS modules
  modules.nixos = {
    kernel.type = "lts";

    network = {
      networkManager = true;
      mdns = true;
    };

    # Enable SOPS for secret management
    security.sops.enable = true;

    # Enable titan network drive mount
    storage.networkDrives = {
      enable = true;
      enableTitan = true;
      # Disable automount timeout to prevent services from stopping.
      # Containers that require this mount stop when the 60s timeout unmounts it.
      titanIdleTimeout = 0;
    };
  };

  # Authenticate once with `sudo tailscale up`, then approve the LAN route.
  services.tailscale = {
    enable = true;
    useRoutingFeatures = "server";
    extraSetFlags = [
      "--advertise-routes=192.168.1.0/24"
      "--accept-dns=false"
    ];
  };

  # Tailnet-only resolver: every *.local.solivan.dev name -> Rinoa's Tailscale IP.
  # Tailscale split DNS points local.solivan.dev here, so clients on a network that
  # overlaps 192.168.1.0/24 still reach Rinoa. Pi-hole keeps serving the LAN.
  services.dnsmasq = {
    enable = true;
    resolveLocalQueries = false;
    settings = {
      interface = "tailscale0";
      # bind-dynamic, not bind-interfaces: dnsmasq can start before tailscaled
      # gives tailscale0 its IPv4, and bind-interfaces then never binds it.
      bind-dynamic = true;
      no-resolv = true;
      address = "/local.solivan.dev/100.119.130.39";
    };
  };
  networking.firewall.interfaces.tailscale0 = {
    allowedUDPPorts = [53];
    allowedTCPPorts = [53];
  };

  # Central logging (docs/logging.md): Loki and Grafana here, an Alloy agent on
  # every server. This one also ships Traefik's access log.
  modules.nixos.services.logging = {
    loki = {
      enable = true;
      listenAddress = "192.168.1.110";
    };
    grafana = {
      enable = true;
      listenAddress = "192.168.1.110";
      # Traefik runs on this host, so it arrives from a Docker network.
      extraSources = ["172.16.0.0/12"];
      gotifyUrl = "http://192.168.1.185:8070";
      expectedHosts = ["vincent" "rinoa" "aerith"];
    };
    alloy = {
      enable = true;
      traefikAccessLog.enable = true;
    };
  };

  # Nightly image scan against Vincent's Trivy server (docs/docker.md).
  modules.nixos.services.imageScan.scanner.enable = true;

  # Enable Docker
  modules.nixos.docker.enable = true;

  # Compose returning successfully only proves that Docker accepted the start
  # request. This gate verifies the resulting container and application state.
  modules.nixos.docker.healthCheck = {
    enable = true;
    listenAddress = "192.168.1.110";
    expectedContainers =
      [
        "traefik"
        "watchtower"
        "crowdsec"
        "crowdsec-bouncer-traefik"
        "portainer"
        "flaresolverr"
        "cloudflare-tunnel"
        "vaultwarden"
        "prowlarr-abb"
        "prowlarr"
        "audiobookshelf"
        "bookorbit"
        "linkwarden"
        "linkwarden-db"
        "linkwarden-search"
        "libbyrip-converter"
        "forgejo-db"
        "forgejo"
        "zotero-webdav"
        "opengist"
        "rustdesk-hbbs"
        "rustdesk-hbbr"
        "seerr"
        "sportarr"
        "obsidian-livesync"
        "searxng"
        "actual-budget"
        "paisa"
      ]
      ++ lib.optionals containers.httpsms.enable [
        "httpsms-db"
        "httpsms-redis"
        "httpsms-api"
        "httpsms-web"
      ]
      ++ lib.optionals containers.events.enable ["events"]
      ++ lib.optionals containers.git-pages.enable ["git-pages" "sites-router"]
      ++ lib.optionals containers.artifacts.enable ["artifacts"];
    mounts = ["/mnt/titan"];
    # Terra-backed routes are monitored by Vincent's Uptime Kuma so a Terra
    # outage does not block Rinoa's NixOS activation.
    httpChecks =
      [
        {
          name = "Linkwarden routed";
          url = "https://linkwarden.local.solivan.dev/login";
        }
        {
          name = "Actual Budget routed";
          url = "https://budget.local.solivan.dev/";
        }
        {
          name = "Paisa routed";
          url = "https://ledger.local.solivan.dev/";
        }
        {
          name = "Portainer direct";
          url = "http://127.0.0.1:9000/api/status";
        }
        {
          name = "Flaresolverr direct";
          url = "http://127.0.0.1:8191/";
        }
        {
          name = "Sportarr direct";
          url = "http://127.0.0.1:1867/ping";
        }
        {
          name = "Prowlarr direct";
          url = "http://127.0.0.1:9696/ping";
        }
        {
          name = "Prowlarr ABB direct";
          url = "http://127.0.0.1:9697/ping";
        }
        {
          name = "Forgejo routed";
          url = "https://forge.local.solivan.dev/api/healthz";
        }
        {
          name = "Vaultwarden routed";
          url = "https://vaultwarden.local.solivan.dev/alive";
        }
        {
          name = "Audiobookshelf routed";
          url = "https://audiobookshelf.local.solivan.dev/healthcheck";
        }
        {
          name = "Zotero WebDAV routed";
          url = "https://zotero.local.solivan.dev/";
          acceptedStatusCodes = ["200" "401"];
        }
        {
          name = "OpenGist routed";
          url = "https://gist.local.solivan.dev/healthcheck";
        }
        {
          name = "Obsidian LiveSync routed";
          url = "https://obsidian-db.local.solivan.dev/_up";
          acceptedStatusCodes = ["200" "401"];
        }
        {
          name = "Seerr direct";
          url = "http://127.0.0.1:5055/api/v1/settings/public";
        }
        {
          name = "SearXNG direct";
          url = "http://127.0.0.1:8888/healthz";
        }
      ]
      ++ lib.optionals containers.httpsms.enable [
        {
          name = "httpSMS API routed";
          url = "https://httpsms-api.local.solivan.dev/health";
        }
      ]
      ++ lib.optionals (containers.events.enable && containers.events.lanPreview) [
        {
          name = "events routed";
          url = "https://events.local.solivan.dev/healthz";
        }
      ];
    afterUnits =
      [
        "docker-container-finance.service"
        "docker-container-traefik.service"
        "docker-container-watchtower.service"
        "docker-container-crowdsec.service"
        "docker-container-portainer.service"
        "docker-container-flaresolverr.service"
        "docker-container-cloudflare-tunnel.service"
        "docker-container-vaultwarden.service"
        "docker-container-prowlarr-abb.service"
        "docker-container-prowlarr.service"
        "docker-container-audiobookshelf.service"
        "docker-container-bookorbit.service"
        "docker-container-linkwarden.service"
        "docker-container-libbyrip-converter.service"
        "docker-container-forgejo.service"
        "docker-container-zotero-webdav.service"
        "docker-container-opengist.service"
        "docker-container-rustdesk.service"
        "docker-container-seerr.service"
        "docker-container-sportarr.service"
        "docker-container-obsidian-livesync.service"
        "docker-container-searxng.service"
      ]
      ++ lib.optionals containers.httpsms.enable ["docker-container-httpsms.service"]
      ++ lib.optionals containers.events.enable ["docker-container-events.service"]
      ++ lib.optionals containers.git-pages.enable ["docker-container-git-pages.service"]
      ++ lib.optionals containers.artifacts.enable ["docker-container-artifacts.service"];
  };

  # Per-container outbound destination watch (docs/security.md#egress-watch).
  # Learning from 2026-12-21. After four weeks: export, review and commit the
  # allowlist, then set mode = "enforce".
  modules.nixos.services.egressWatch = {
    enable = true;
    allowlistFile = ./egress-allowlist.toml;
  };

  # Enable Docker containers
  modules.nixos.docker.containers = {
    finance.enable = true;
    security-stack = {
      enable = true;
      role = "sensor";
      interfaces = ["ens18"];
      serverAddress = "192.168.1.185";
    };
    traefik = {
      enable = true;
      domain = "local.solivan.dev";
      dashboard.enable = true;
      # cloudflareTokenFile automatically uses SOPS when sops.enable = true
    };
    crowdsec = {
      enable = true;
      domain = "local.solivan.dev";
      subdomain = "crowdsec";
    };
    # Retired: the tunnel carries public traffic, so nothing needs the
    # terra.nightconcept.net A record it kept updated. Module kept for reuse.
    ddclient.enable = false;
    portainer.enable = true;
    watchtower = {
      enable = true;
      schedule = "0 0 4 * * *";
    };
    flaresolverr.enable = true;
    cloudflare-tunnel.enable = true;
    vaultwarden.enable = true;
    prowlarr-abb.enable = true;
    prowlarr.enable = true;
    audiobookshelf.enable = true;
    bookorbit.enable = true;
    linkwarden.enable = true;
    libbyrip-converter.enable = true;
    nextcloud.enable = false;
    forgejo = {
      enable = true;
      # Local disk; Titan SMB metadata latency stalled Git operations (plan 003).
      remoteDataPath = "/var/lib/docker-containers/forgejo/data";
      signingKey = "1C5E44D950920340"; # Your GPG key ID
      signingName = "Danny Solivan";
      signingEmail = "dark@nightconcept.net";
      # Runner and queue health for Vincent's Uptime Kuma (docs/forgejo-runners.md).
      # Add "auron" once it is registered. "cloud-windows" becomes
      # "quistis-windows" at the rename cutover (docs/quistis.md).
      ciHealth = {
        enable = true;
        listenAddress = "192.168.1.110";
        expectedRunners = ["vincent-runner-1" "vincent-runner-2" "vincent-runner-3" "quistis-windows" "auron-macos"];
      };
    };
    zotero-webdav.enable = true;
    obsidian-livesync = {
      enable = true;
      dataPath = "/var/lib/docker-containers/obsidian-livesync/data";
    };
    opengist.enable = true;
    rustdesk.enable = true;
    pricebuddy.enable = true;
    seerr.enable = true;
    sportarr.enable = true;
    searxng.enable = true;
    # Enable after the external setup in docs/docker.md (Firebase, Turnstile,
    # SOPS values, gateway phone). httpSMS first, then events.
    httpsms.enable = false;
    # LAN test at https://events.local.solivan.dev until then: texts go to
    # the log. Drop lanPreview to go live through the tunnel.
    events = {
      enable = true;
      lanPreview = true;
    };
    # Static sites for forge repos. LAN name only until the Cloudflare tunnel
    # hostname exists (docs/docker.md); then set public = true.
    git-pages.enable = true;
    # Agent-written HTML pages that expire. LAN name only until the Cloudflare
    # tunnel hostname exists (docs/docker.md); then set public = true.
    artifacts.enable = true;
  };

  # System packages for server management
  environment.systemPackages = with pkgs; [
    home-manager
  ];

  system.stateVersion = "24.05";
}
