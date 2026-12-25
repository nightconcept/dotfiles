{
  config,
  lib,
  pkgs,
  ...
}: let
  cfg = config.modules.nixos.docker;
in {
  imports = [
    ./arr-fail-downloads.nix
    ./health-check.nix

    # Core infrastructure
    ./containers/traefik
    ./containers/portainer
    ./containers/watchtower
    ./containers/crowdsec
    ./containers/security-stack
    ./containers/finance

    # CI/CD runners
    ./containers/forgejo-runner

    # Media services
    ./containers/jellyfin
    ./containers/aurral
    ./containers/plex
    ./containers/libbyrip-converter

    # *arr stack
    ./containers/bazarr
    ./containers/prowlarr
    ./containers/radarr
    ./containers/recyclarr
    ./containers/sonarr
    ./containers/sonarr-anime

    ./containers/audiobookshelf
    ./containers/bookorbit

    # Add other containers as default.nix files are created

    ./containers/cloudflare-tunnel
    ./containers/ddclient
    # ./containers/enshrouded
    ./containers/flaresolverr
    ./containers/artifacts
    ./containers/forgejo
    ./containers/git-pages
    ./containers/freshrss
    ./containers/gotify
    ./containers/events
    ./containers/httpsms
    ./containers/homepage
    ./containers/immich
    ./containers/linkwarden
    # ./containers/minecraft
    ./containers/nextcloud
    ./containers/obsidian-livesync
    ./containers/opengist
    ./containers/rustdesk
    ./containers/pricebuddy
    ./containers/seerr
    ./containers/sportarr
    # ./containers/open-webui
    # ./containers/palworld
    ./containers/prowlarr-abb
    # ./containers/readarr
    # ./containers/readarr-books
    ./containers/searxng
    ./containers/uptime-kuma
    ./containers/vaultwarden
    # ./containers/wg-easy
    ./containers/zotero-webdav
  ];

  options.modules.nixos.docker = {
    enable = lib.mkEnableOption "Docker container runtime";

    package = lib.mkOption {
      type = lib.types.package;
      default = pkgs.docker;
      defaultText = lib.literalExpression "pkgs.docker";
      description = "The Docker package to use";
    };

    composePackage = lib.mkOption {
      type = lib.types.package;
      default = pkgs.docker-compose;
      defaultText = lib.literalExpression "pkgs.docker-compose";
      description = "The docker-compose package to use";
    };

    dockerComposeProjects = lib.mkOption {
      type = lib.types.attrs;
      default = {};
      description = "Docker Compose projects to manage";
    };

    networks = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [];
      description = ''
        Extra user-defined bridge networks. Each gets a
        docker-network-<name> unit, like the shared proxy network.
      '';
    };

    swarm = {
      enable = lib.mkOption {
        type = lib.types.bool;
        default = false;
        description = "Enable Docker Swarm mode (disables live-restore)";
      };
    };
  };

  config = lib.mkIf cfg.enable {
    virtualisation.docker = {
      enable = true;
      package = cfg.package;
      enableOnBoot = true;
      autoPrune = {
        enable = true;
        dates = "weekly";
        # --volumes only removes anonymous volumes no container references.
        flags = ["--all" "--volumes"];
      };
      # Swarm mode requires live-restore to be disabled
      daemon.settings = lib.mkIf cfg.swarm.enable {
        live-restore = false;
      };
    };

    users.users.danny.extraGroups = ["docker"];

    environment.systemPackages = [
      cfg.composePackage
      pkgs.lazydocker
      pkgs.yq # For manipulating docker-compose.yml files
    ];

    # Create base directories
    systemd.tmpfiles.rules = [
      "d /var/lib/docker-containers 0755 root root -"
    ];

    # Compose reads these files as root. Create them privately before individual
    # modules write credentials, and repair permissions on existing installations.
    systemd.services =
      lib.mapAttrs' (name: _: let
        serviceName =
          if name == "forgejo-runner"
          then "forgejo-runners"
          else if name == "uptime-kuma"
          then "uptimekuma"
          else name;
        environmentFile = "/var/lib/docker-containers/${serviceName}/.env";
      in
        lib.nameValuePair "docker-container-${serviceName}" {
          preStart = lib.mkBefore ''
            if [ ! -e ${environmentFile} ]; then
              ${pkgs.coreutils}/bin/install -D -m 0600 /dev/null ${environmentFile}
            fi
            ${pkgs.coreutils}/bin/chmod 0600 ${environmentFile}
          '';
        }) (lib.filterAttrs (_: container: container.enable or false) cfg.containers)
      // {
        # Create proxy network for containers
        docker-network-proxy = {
          description = "Create Docker proxy network";
          after = ["docker.service"];
          requires = ["docker.service"];
          wantedBy = ["multi-user.target"];
          script = ''
            ${pkgs.docker}/bin/docker network ls | grep -q proxy || \
            ${pkgs.docker}/bin/docker network create proxy
          '';
          serviceConfig = {
            Type = "oneshot";
            RemainAfterExit = true;
          };
        };
      }
      // lib.listToAttrs (map (name:
        lib.nameValuePair "docker-network-${name}" {
          description = "Create Docker ${name} network";
          after = ["docker.service"];
          requires = ["docker.service"];
          wantedBy = ["multi-user.target"];
          script = ''
            ${pkgs.docker}/bin/docker network inspect ${name} >/dev/null 2>&1 || \
            ${pkgs.docker}/bin/docker network create ${name}
          '';
          serviceConfig = {
            Type = "oneshot";
            RemainAfterExit = true;
          };
        })
      cfg.networks);
  };
}
