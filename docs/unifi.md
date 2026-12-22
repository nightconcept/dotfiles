# UniFi (UCG): DHCP reservations from hosts.toml

The UCG (192.168.1.1) serves DHCP for the Default network. `lib/hosts.toml` is
the record of which machine has which address; the UCG follows it.
History of the cutover from Pi-hole DHCP: home's `docs/plans/dhcp-migration.md`.

## What reads hosts.toml

| Consumer | What it does |
|---|---|
| Home Manager SSH module (`modules/home/programs/ssh.nix`) | A `Host` block per machine, so `ssh vincent` works at home and over the tailnet |
| `just lan-check` | Read-only: reports drift between the file and the UCG |
| `just lan-apply` | Creates or fixes UCG reservations to match the file, after you confirm |
| `just lan-dump` | Lists every client the UCG knows: name, MAC, reservation, live IP |
| `lan-hosts-check` timer on vincent | Runs the check daily at 09:00; sends a Gotify alert on drift |

The check reports: a reservation that differs from the file, a machine online at
another address, an address held by a different MAC, a machine with no MAC
(so not reserved), and a UCG reservation that the file does not list.

## Change an address

1. Edit `lib/hosts.toml` (and the row in [network.md](network.md)).
2. `just lan-check` to see the difference, then `just lan-apply`.
3. Renew the machine's lease (reboot, or reconnect its network) and run
   `just lan-check` again. It must report no drift.
4. Commit. Rebuild hosts to refresh their SSH config.

To add a machine: `just lan-dump` gives its MAC; add an entry, then apply.

## Dependency: admin access to the UCG

Both the scripts and the `unifi-network` MCP server sign in to the UCG with the
same account. Nothing here works without it.

- **Credentials** live in home's `.env` (git-ignored): `UNIFI_NETWORK_HOST`,
  `UNIFI_NETWORK_USERNAME`, `UNIFI_NETWORK_PASSWORD`, `UNIFI_NETWORK_VERIFY_SSL`.
  The `just lan-*` recipes read that file (override with `UNIFI_ENV_FILE`).
- **Account:** use a local UCG admin (UniFi OS → Admins & Users → create a
  "restricted to local access" admin with Network full management). A
  Ubiquiti SSO account can need MFA and locks after failed logins. On
  2026-12-12 the SSO account in `.env` answered `SSO Account locked`, which
  blocked the MCP server and the scripts together.
- **MCP server** (`unifi-network-mcp`, PyPI): for agent work on the network,
  such as reading clients, firewall and Wi-Fi settings. The launcher is
  `~/.config/unifi-mcp/run-network.sh`: it loads home's `.env` and runs
  `uvx unifi-network-mcp@<version>`. Pin the version instead of `@latest`; 0.57.4
  was in use on 2026-12-12. Per harness:

  | Harness | Setup |
  |---|---|
  | Claude Code | `claude mcp add --scope user unifi-network -- $HOME/.config/unifi-mcp/run-network.sh` |
  | Codex | `[mcp_servers.unifi-network]` with `command` set to the launcher's absolute path, in `~/.codex/config.toml` |
  | Others | A stdio server: run the launcher script |

  Read tools are safe. Ask the user before any tool that changes the UCG.

  The MCP server signs in with a session, not an API key. Tools that need
  `UNIFI_NETWORK_API_KEY` fail, for example `unifi_create_firewall_zone`. Firewall
  policies, port profiles and port overrides work with the session.

## Networks other than Default

`just lan-apply` writes every reservation on the Default network. Do not run it
for a host on another network, such as the R7800 on IoT VLAN 2
([network.md](network.md#vlans-and-the-ucg-ports)): it would put an IoT address on
Default. Set those reservations in the UCG, or teach the script to pick the
network whose subnet holds the address.

## Turn on the daily check (vincent)

The timer is built but off: sops-nix fails activation for a declared secret it
cannot find.

1. `just edit-sops` and add the key `unifi/network_env` as a block string with
   the four `UNIFI_NETWORK_*=value` lines. Do not paste the password into a
   shell command.
2. In `hosts/nixos/vincent/default.nix`, set
   `modules.nixos.services.lanHostsCheck.enable = true`.
3. Rebuild vincent. Test with `sudo systemctl start lan-hosts-check` and
   `journalctl -u lan-hosts-check`.

The check logs in once a day. Do not move it to an Uptime Kuma HTTP monitor:
that would log in every minute and can lock the account.
