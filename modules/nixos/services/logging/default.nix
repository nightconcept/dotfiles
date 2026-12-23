# Central logging: Loki (store), Grafana (UI and alerts) and Alloy (agent).
# Vincent runs the store; every NixOS server runs the agent. Debian and Ubuntu
# hosts run the same agent through modules/linux/services/alloy.py.
# Runbook: docs/logging.md.
{lib, ...}: {
  imports = [
    ./loki.nix
    ./grafana.nix
    ./alloy.nix
  ];

  options.modules.nixos.services.logging = {
    lokiUrl = lib.mkOption {
      type = lib.types.str;
      default = "http://192.168.1.185:3100";
      description = "Base URL of the central Loki's push front. Agents push to it. Grafana reads it only when Loki runs on another host.";
    };

    lanSources = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = ["192.168.1.0/24"];
      description = "IPv4 networks allowed to reach Loki and Grafana through the host firewall.";
    };
  };
}
