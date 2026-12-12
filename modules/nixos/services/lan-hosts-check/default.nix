# Daily drift check between lib/hosts.toml and the UCG's DHCP reservations.
# Runs scripts/lan-hosts.py check; on drift or failure it sends the report to
# Gotify. Once a day, so the UCG login is not hammered (a locked account blocks
# the unifi-network MCP too). Runbook: docs/unifi.md.
{
  config,
  lib,
  pkgs,
  ...
}: let
  cfg = config.modules.nixos.services.lanHostsCheck;

  check = pkgs.writeShellApplication {
    name = "lan-hosts-check";
    runtimeInputs = [pkgs.python3 pkgs.curl];
    text = ''
      set +e
      report=$(python3 ${../../../../scripts/lan-hosts.py} check --hosts ${../../../../lib/hosts.toml} 2>&1)
      status=$?
      set -e
      echo "$report"
      [ "$status" -eq 0 ] && exit 0
      token=$(cat ${lib.escapeShellArg cfg.gotifyTokenFile})
      curl -fsS -o /dev/null "${cfg.gotifyUrl}/message" \
        -H "X-Gotify-Key: $token" \
        --form-string "title=LAN hosts drift from hosts.toml" \
        --form-string "message=$report" \
        --form-string "priority=5"
    '';
  };
in {
  options.modules.nixos.services.lanHostsCheck = {
    enable = lib.mkEnableOption "the daily hosts.toml vs UCG reservation check";

    gotifyUrl = lib.mkOption {
      type = lib.types.str;
      description = "Gotify base URL for drift alerts.";
    };

    gotifyTokenFile = lib.mkOption {
      type = lib.types.str;
      description = "File holding the Gotify application token.";
    };
  };

  config = lib.mkIf cfg.enable {
    # KEY=value lines: UNIFI_NETWORK_HOST, _USERNAME, _PASSWORD, _VERIFY_SSL.
    sops.secrets."unifi/network_env" = {
      owner = "root";
      mode = "0400";
    };

    systemd.services.lan-hosts-check = {
      description = "Compare hosts.toml with the UCG's DHCP reservations";
      after = ["network-online.target" "gotify-provision.service"];
      wants = ["network-online.target"];
      # Read by the script itself, so systemd does not reinterpret quotes or $ in the password.
      environment.UNIFI_ENV_FILE = config.sops.secrets."unifi/network_env".path;
      serviceConfig = {
        Type = "oneshot";
        ExecStart = lib.getExe check;
      };
    };

    systemd.timers.lan-hosts-check = {
      wantedBy = ["timers.target"];
      timerConfig = {
        OnCalendar = "*-*-* 09:00:00";
        RandomizedDelaySec = "15min";
        Persistent = true;
      };
    };
  };
}
