# DGM package server: Titan's Games folder, read-only, over plain HTTP on the LAN.
# Vincent reads Mog over Locke's storage bridge (vmbr3), so each byte crosses the LAN once.
# Ember's installer fetches packages here with Range requests, so an interrupted install resumes.
# Integrity comes from DGM's manifests (SHA-256 per file), not from the transport.
# /staging/ serves /srv/dgm-staging, which danny writes over SSH (rsync), so the DGL team can
# stage test packages and server setups without a rebuild. It is never Titan.
# /mnt/titan-rw/Games is a second, read-write mount of the same share for danny only, used for DGM
# package conversions; nginx serves only the read-only one. It sits one level down so DGM sees a
# Titan root (/mnt/titan-rw) holding a real Games folder: DGM refuses a symlinked or "." layout.
{config, ...}: let
  root = "/mnt/titan-games";
  rwRoot = "/mnt/titan-rw";
  rw = "${rwRoot}/Games";
  staging = "/srv/dgm-staging";
  port = 8088;
in {
  systemd.tmpfiles.rules = [
    "d ${staging} 0755 danny users -"
    "d ${rwRoot} 0755 root root -"
  ];

  systemd.mounts = [
    {
      description = "Titan Games folder, read-only, for the DGM package server";
      what = "//10.77.0.10/titan/Games";
      where = root;
      type = "cifs";
      options = "ro,credentials=${config.sops.secrets."network/titan_credentials".path},file_mode=0444,dir_mode=0555,iocharset=utf8,nofail,_netdev,x-systemd.automount,x-systemd.mount-timeout=10";
      after = ["network-online.target"];
      wants = ["network-online.target"];
    }
    # The DGL team's package conversions (DGM repacks) write Titan here over vmbr3. Only danny can
    # write through it (uid danny, 0644/0755); nginx never serves it.
    {
      description = "Titan Games folder, read-write for danny, for DGM package conversions";
      what = "//10.77.0.10/titan/Games";
      where = rw;
      type = "cifs";
      options = "rw,credentials=${config.sops.secrets."network/titan_credentials".path},uid=danny,gid=users,forceuid,forcegid,file_mode=0644,dir_mode=0755,iocharset=utf8,nofail,_netdev,x-systemd.automount,x-systemd.mount-timeout=10";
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
    {
      description = "Automount Titan Games folder (read-write, danny only)";
      where = rw;
      wantedBy = ["multi-user.target"];
      automountConfig.TimeoutIdleSec = "600";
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
