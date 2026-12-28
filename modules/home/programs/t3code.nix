# T3 Code provider settings.
#
# T3 Code installs itself (`t3 install`, `t3 up`) and rewrites ~/.t3/userdata/settings.json
# as you use it (favorites, folded projects). So this module does not own the file:
# on each switch it deep-merges the providers below into `providerInstances` and
# leaves every other key alone. T3 reloads the file while it runs.
# Provider settings changed in T3's UI survive until the next switch, which puts
# back the values set here. See docs/t3code.md.
{
  config,
  lib,
  pkgs,
  ...
}: let
  moduleLib = import ../../../lib/module {inherit lib;};
  inherit (moduleLib) mkBoolOpt;

  cfg = config.modules.home.programs.t3code;
  home = config.home.homeDirectory;

  providerInstances =
    {
      claudeAgent = {
        driver = "claudeAgent";
        usageAccess = "allowed";
      };
      codex = {
        driver = "codex";
        usageAccess = "allowed";
      };
      pi = {
        driver = "pi";
        enabled = true;
        usageAccess = "allowed";
      };
      antigravity = {
        driver = "antigravity";
        enabled = true;
        usageAccess = "allowed";
      };
    }
    // lib.optionalAttrs cfg.hermes.enable {
      # Edea, through Hermes's ACP server. It attaches to the running hermes-gateway,
      # so threads share Edea's memory, skills and approval rules (docs/hermes.md).
      hermes = {
        driver = "acpRegistry";
        displayName = "Edea (Hermes)";
        enabled = true;
        config = {
          source = "local";
          commandPath = "${home}/.hermes/hermes-agent/.hermes/bin/hermes";
          commandArgs = ["acp"];
        };
      };
    };

  managed = pkgs.writeText "t3-provider-instances.json" (builtins.toJSON providerInstances);
in {
  options.modules.home.programs.t3code = {
    enable = mkBoolOpt false "Manage T3 Code's provider settings";
    hermes.enable = mkBoolOpt false "Add Edea (Hermes) to T3 Code as an ACP provider";
  };

  config = lib.mkIf cfg.enable {
    # Agents run in transient user scopes. By default systemd stops the whole scope
    # when the kernel OOM-kills one process in it, which ends every agent session
    # there. Let only that process die. Applies to all of this user's units.
    systemd.user.settings.Manager.DefaultOOMPolicy = "continue";

    # T3 starts agents from its own user service, whose PATH has no Nix profile
    # since the 2026-12-28 upgrade to Ubuntu 26.04, so it couldn't find claude,
    # codex, pi or agy. T3 writes t3code.service itself, so add PATH as a drop-in.
    xdg.configFile."systemd/user/t3code.service.d/path.conf".text = ''
      [Service]
      Environment=PATH=${home}/.nix-profile/bin:/nix/var/nix/profiles/default/bin:${home}/.local/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
    '';

    home.activation.t3codeProviders = lib.hm.dag.entryAfter ["writeBoundary"] ''
      settings="${home}/.t3/userdata/settings.json"
      $DRY_RUN_CMD mkdir -p "$(dirname "$settings")"
      [ -s "$settings" ] || { [ -n "''${DRY_RUN:-}" ] || echo '{}' > "$settings"; }
      tmp="$(mktemp "$settings.XXXXXX")"
      if ${pkgs.jq}/bin/jq --slurpfile managed ${managed} \
          '.providerInstances = ((.providerInstances // {}) * $managed[0])' \
          "$settings" > "$tmp"; then
        if cmp -s "$tmp" "$settings" || [ -n "''${DRY_RUN:-}" ]; then
          rm -f "$tmp"
        else
          chmod 600 "$tmp" && mv "$tmp" "$settings"
        fi
      else
        rm -f "$tmp"
        echo "t3code: can't merge providers into $settings (not valid JSON?); left it unchanged." >&2
      fi
    '';
  };
}
