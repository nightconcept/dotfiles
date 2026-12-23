# Fleet check

Every morning at 07:00, terra checks the fleet and posts one short report to Gotify
(application `fleet-check`). It replaced Hermes's "Daily fleet check" and "Nightly
fleet security report" cron jobs on 2026-12-23. No model runs: a script collects the
facts and fixed rules decide what needs attention, so the same fleet state always
gives the same report.

Code: `modules/linux/services/fleet_check/`. Tests: `tests/test_fleet_check.py`.

## What it checks

| Check | Hosts | Needs attention when |
|---|---|---|
| SSH reachability | terra, barrett, rinoa, vincent, aerith, tidus, cloud, locke | SSH fails |
| Ping | mog, valefor | no answer |
| Security updates (`-security` pocket) | Debian and Ubuntu hosts | `unattended-upgrades` isn't installed |
| Last rebuild | NixOS hosts | more than 14 days ago |
| Fullest local disk, and the titan share | all SSH hosts, mog | 85% or more |
| VMs | locke | a VM other than garnet isn't running |
| NordVPN, qBittorrent, stalled downloads | barrett | VPN down, service down, a download is `stalledDL` |
| pwn.watch | new incidents since the last run | an incident names software in `FLEET_SOFTWARE` |

locke is reached as `root@192.168.1.188`, because it isn't in DNS and filters ICMP.
Network shares (cifs, nfs) don't count as local disks; titan is checked once, from
terra's `/mnt/titan`.

The pwn.watch filter matches product names only. Language and incident-type tags
(`python`, `rce`, `cisa-kev`) matched software the fleet doesn't run, so they were
dropped. Add a name to `FLEET_SOFTWARE` when the fleet starts running something new.

The Gotify priority is 6 when something needs attention and 3 when all is clear.

## Example

```text
Fleet check: 1 issue
Wed 23 Dec, 07:00

Needs attention
- pwn.watch, critical: llama.cpp ggml-rpc unauthenticated out-of-bounds read/write (CVE-2026-155920, CVSS 9.8). https://pwn.watch/i/llama-cpp-ggml-rpc-oob-cve-2026-155920

Hosts
terra: Ubuntu 24.04.5 LTS, 0 security updates, disk 84%
rinoa: NixOS 27.05, rebuilt 22 Dec, disk 53%
locke: Debian GNU/Linux 13, 0 security updates, 4 of 5 VMs running, disk 43%
mog: up, titan 67% full
valefor: up

Barrett: NordVPN connected (us12586.nordvpn.com), qBittorrent running, 12 torrents, none stalled
pwn.watch: nothing new for the fleet.
```

## Run it

- Print a report without sending it: `fleet-check --print` (state goes to
  `~/.local/state/fleet-check`, separate from the timer's).
- Send one now: `sudo systemctl start fleet-check.service`, then
  `journalctl -u fleet-check -n 30`.

The unit runs as `danny`, whose SSH keys reach the fleet. The timer's pwn.watch state
is in `/var/lib/fleet-check/`; delete it to report the last 7 days again.

## Gotify token (once)

Deploy Vincent first, which creates the `fleet-check` application. Then copy its token
to terra. The file stays root-only; systemd passes it to the unit as a credential.

```bash
ssh vincent sudo cat /var/lib/docker-containers/gotify/tokens/fleet-check.token \
  | sudo install -m 600 -o root -g root /dev/stdin /etc/fleet-check/gotify.token
```
