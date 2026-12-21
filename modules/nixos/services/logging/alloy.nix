# Alloy: the log agent. Reads journald (which also holds Docker container
# logs on hosts using the journald log driver) and pushes to the central Loki.
# The .alloy fragments in shared/alloy are shared with the pyinfra module
# modules/linux/services/alloy.py, so NixOS and Debian hosts label alike.
{
  config,
  lib,
  ...
}: let
  logging = config.modules.nixos.services.logging;
  cfg = logging.alloy;
  fragments = ../../../../shared/alloy;
in {
  options.modules.nixos.services.logging.alloy = {
    enable = lib.mkEnableOption "the Alloy log agent (journald to the central Loki)";
  };

  config = lib.mkIf cfg.enable (lib.mkMerge [
    {
      services.alloy = {
        enable = true;
        extraFlags = ["--disable-reporting"];
      };

      environment.etc = {
        "alloy/write.alloy".text = ''
          loki.write "central" {
            endpoint {
              url = "${logging.lokiUrl}/loki/api/v1/push"
            }
          }
        '';
        "alloy/journal.alloy".source = "${fragments}/journal.alloy";
      };

      modules.nixos.docker.healthCheck = lib.mkIf config.modules.nixos.docker.healthCheck.enable {
        afterUnits = ["alloy.service"];
        httpChecks = [
          {
            name = "Alloy agent";
            url = "http://127.0.0.1:12345/-/ready";
          }
        ];
      };
    }
  ]);
}
