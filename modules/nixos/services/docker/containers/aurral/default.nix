{
  config,
  lib,
  pkgs,
  ...
}: let
  cfg = config.modules.nixos.docker.containers.aurral;
  stateDir = "/home/danny/docker/aurral/config";
  mediaDir = "/mnt/titan/aurral";
  compose = "${pkgs.docker-compose}/bin/docker-compose -f ${./docker-compose.yml}";
in {
  options.modules.nixos.docker.containers.aurral.enable =
    lib.mkEnableOption "the Aurral music service on Aerith";

  config = lib.mkIf cfg.enable {
    virtualisation.docker.enable = true;
    systemd.tmpfiles.rules = [
      "d ${stateDir} 0700 danny users -"
      "d /home/danny/docker/aurral/empty-inbox 0555 danny users -"
    ];

    systemd.services.docker-container-aurral = {
      description = "Aurral music pilot";
      wantedBy = ["multi-user.target"];
      requires = ["docker.service"];
      bindsTo = ["mnt-titan.mount"];
      after = ["docker.service" "mnt-titan.mount"];
      unitConfig.RequiresMountsFor = "/mnt/titan";
      restartTriggers = [./docker-compose.yml];
      environment = {
        AURRAL_CONFIG_DIR = stateDir;
        AURRAL_MEDIA_DIR = mediaDir;
      };
      preStart = ''
        ${pkgs.util-linux}/bin/mountpoint -q /mnt/titan
        ${pkgs.coreutils}/bin/mkdir -p ${mediaDir}
      '';
      serviceConfig = {
        Type = "oneshot";
        RemainAfterExit = true;
        ExecStart = "${compose} --project-name aurral up -d --wait --wait-timeout 120";
        ExecStop = "${compose} --project-name aurral down";
      };
    };
  };
}
