# Network drives (CIFS/SMB) configuration module
{
  config,
  lib,
  pkgs,
  ...
}:
with lib; let
  cfg = config.modules.nixos.storage.networkDrives;

  # Default titan mount configuration
  titanMount = {
    name = "titan";
    source = cfg.titanSource;
    credentials = "/run/secrets/network/titan_credentials";
  };

  waitsForServer = mount: cfg.titanWaitForServer && mount.name == "titan";

  # Lists the share instead of testing the port: Samba can listen before the
  # storage pool behind the share is mounted.
  waitForTitan = pkgs.writeShellScript "wait-for-titan" ''
    until ${pkgs.coreutils}/bin/timeout 15 ${pkgs.samba}/bin/smbclient \
      ${escapeShellArg titanMount.source} -A ${escapeShellArg titanMount.credentials} \
      -c ls >/dev/null 2>&1; do
      echo "Titan is not served yet at ${titanMount.source}; retrying in 5 seconds"
      ${pkgs.coreutils}/bin/sleep 5
    done
  '';
in {
  options.modules.nixos.storage.networkDrives = {
    enable = mkEnableOption "Network drive mounting";

    enableTitan = mkOption {
      type = types.bool;
      default = false;
      description = "Enable default titan network mount";
    };

    titanSource = mkOption {
      type = types.str;
      default = "//192.168.1.167/titan";
      description = "Titan share path. Hosts on the Locke storage network use Mog's private address.";
    };

    titanIdleTimeout = mkOption {
      type = types.int;
      default = 60;
      description = "Timeout in seconds before unmounting titan when idle (0 to disable)";
    };

    titanWaitForServer = mkOption {
      type = types.bool;
      default = false;
      description = ''
        Hold the titan mount until its server answers, with no time limit. Units
        that need the mount stay queued and start when it is ready. Docker can
        also wait, so enable this only on hosts that are of no use without Titan.
      '';
    };

    titanHard = mkOption {
      type = types.bool;
      default = false;
      description = ''
        Wait and retry when the titan server stops answering. The CIFS default,
        soft, drops writes and reports it only when the file is closed, which
        leaves full-size files with gaps. Enable it on hosts that write media.
      '';
    };

    mounts = mkOption {
      type = types.listOf (types.submodule {
        options = {
          name = mkOption {
            type = types.str;
            description = "Mount point name";
          };
          source = mkOption {
            type = types.str;
            description = "Network share path (e.g., //192.168.1.167/share)";
          };
          credentials = mkOption {
            type = types.str;
            default = null;
            description = "Path to credentials file";
          };
        };
      });
      default = [];
      description = "Network mounts to configure";
    };
  };

  config = mkIf cfg.enable (let
    # Combine user-defined mounts with titan if enabled
    allMounts = cfg.mounts ++ (optionals cfg.enableTitan [titanMount]);
  in {
    # Create mount points
    systemd.tmpfiles.rules =
      map (
        mount: "d /mnt/${mount.name} 0755 root root -"
      )
      allMounts;

    # Create mount units
    systemd.mounts =
      map (mount: {
        description = "Mount ${mount.name} network share";
        what = mount.source;
        where = "/mnt/${mount.name}";
        type = "cifs";
        options = "credentials=${mount.credentials},uid=1000,gid=100,iocharset=utf8,nofail,_netdev,x-systemd.automount,x-systemd.mount-timeout=10" + optionalString (cfg.titanHard && mount.name == "titan") ",hard";
        wantedBy = [];
        after = ["network-online.target" "nss-lookup.target"] ++ optional (waitsForServer mount) "wait-for-titan.service";
        wants = ["network-online.target"] ++ optional (waitsForServer mount) "wait-for-titan.service";
        requiredBy = [];
      })
      allMounts;

    # A failed mount cancels every unit that requires it, and nothing retries
    # them. So wait here, before the mount, instead of letting it fail.
    systemd.services.wait-for-titan = mkIf (cfg.enableTitan && cfg.titanWaitForServer) {
      description = "Wait until the Titan share is served";
      after = ["network-online.target" "nss-lookup.target"];
      wants = ["network-online.target"];
      restartIfChanged = false;
      serviceConfig = {
        Type = "oneshot";
        TimeoutStartSec = "infinity";
        ExecStart = waitForTitan;
      };
    };

    # Create automount units
    systemd.automounts =
      map (mount: {
        description = "Automount ${mount.name} network share";
        where = "/mnt/${mount.name}";
        wantedBy = ["multi-user.target"];
        automountConfig = {
          TimeoutIdleSec =
            if mount.name == "titan"
            then toString cfg.titanIdleTimeout
            else "60";
          DirectoryMode = "0755";
        };
      })
      allMounts;
  });
}
