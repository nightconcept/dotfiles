# DGM package server: Titan's Games folder, read-only, over plain HTTP on the LAN.
# Rinoa runs on Valefor, so it reads Mog over the LAN and each byte crosses the LAN twice.
# Ember's installer fetches packages here with Range requests, so an interrupted install resumes.
# Integrity comes from DGM's manifests (SHA-256 per file), not from the transport.
# /staging/ serves /srv/dgm-staging, which danny writes over SSH (rsync), so the DGL team can
# stage test packages and server setups without a rebuild. It is never Titan.
{config, ...}: let
  # A read-only mount of its own: Rinoa's /mnt/titan is the whole share, writable.
  root = "/mnt/titan-games";
  staging = "/srv/dgm-staging";
  port = 8088;
in {
  systemd.tmpfiles.rules = [
    "d ${staging} 0755 danny users -"
  ];

  systemd.mounts = [
    {
      description = "Titan Games folder, read-only, for the DGM package server";
      what = "//192.168.1.167/titan/Games";
      where = root;
      type = "cifs";
      options = "ro,credentials=${config.sops.secrets."network/titan_credentials".path},file_mode=0444,dir_mode=0555,iocharset=utf8,nofail,_netdev,x-systemd.automount,x-systemd.mount-timeout=10";
      after = ["network-online.target"];
      wants = ["network-online.target"];
    }
  ];
  systemd.automounts = [
    {
      description = "Automount Titan Games folder (read-only)";
      where = root;
      wantedBy = ["multi-user.target"];
      automountConfig.TimeoutIdleSec = "0";
    }
  ];

  services.nginx = {
    enable = true;
    virtualHosts."dgm-packages" = {
      listen = [
        {
          addr = "0.0.0.0";
          inherit port;
        }
      ];
      inherit root;
      extraConfig = ''
        autoindex off;
        sendfile on;
        tcp_nopush on;
        # Reads from the CIFS mount can block; keep them off the event loop.
        aio threads;
        allow 192.168.1.0/24;
        deny all;
      '';
      locations."/".extraConfig = ''
        limit_except GET HEAD { deny all; }
      '';
      locations."/staging/".extraConfig = ''
        alias ${staging}/;
        limit_except GET HEAD { deny all; }
      '';
    };
  };
  systemd.services.nginx.unitConfig.RequiresMountsFor = [root];

  networking.firewall.allowedTCPPorts = [port];
}
