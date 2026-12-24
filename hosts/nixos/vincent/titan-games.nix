# Titan's Games folder, read-write for danny only, for DGM package conversions (DGM repacks).
# Vincent reads and writes Mog over Locke's storage bridge (vmbr3), off the LAN. The package
# server itself runs on Rinoa (hosts/nixos/rinoa/dgm-packages.nix).
# It sits one level down so DGM sees a Titan root (/mnt/titan-rw) holding a real Games folder:
# DGM refuses a symlinked or "." layout.
{config, ...}: let
  rwRoot = "/mnt/titan-rw";
  rw = "${rwRoot}/Games";
in {
  systemd.tmpfiles.rules = [
    "d ${rwRoot} 0755 root root -"
  ];

  systemd.mounts = [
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
      description = "Automount Titan Games folder (read-write, danny only)";
      where = rw;
      wantedBy = ["multi-user.target"];
      automountConfig.TimeoutIdleSec = "600";
    }
  ];
}
