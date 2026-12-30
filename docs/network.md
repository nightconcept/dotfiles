# Network Topology

LAN: `192.168.1.0/24`. UniFi Cloud Gateway (UCG) Fiber at `192.168.1.1` is the router and DHCP server ([UniFi](unifi.md)), Pi-hole DNS at `192.168.1.101`. Access points: U7 Lite (`192.168.1.206`, UCG port 4) and UniFi Express 7 (`192.168.1.210`, office, at the end of the UCG port 3 run, adopted in AP mode, no DHCP of its own) serve the main LAN. The Netgear R7800 is the IoT AP: UCG port 1, IoT VLAN 2, now at `192.168.2.96` (dynamic).

## VLANs and the UCG ports

| Network | VLAN | Subnet | DHCP | Who is on it |
|---|---|---|---|---|
| Default | 1 (untagged) | `192.168.1.0/24` | UCG, `.6`–`.254` | Everything except UCG port 1 |
| IoT | 2 | `192.168.2.0/24` | UCG, `.6`–`.254` | Everything behind the R7800: its Wi-Fi and LAN ports (Wyze cameras, Samsung, Rest2ndGen) |
| Work | 3 | `192.168.3.0/24` | UCG, `.6`–`.254` | The work laptop only, on SSID `APC-Work` (U7 Lite and Express 7; WPA2/WPA3, client isolation on). Internet only. No port carries it |

| UCG port | Device | Port profile |
|---|---|---|
| 1 (2.5G) | R7800, IoT AP | `IoT access`: native IoT, all tagged VLANs blocked |
| 3 (2.5G) | Run downstairs: master-closet TP-Link 2.5G (unmanaged) → Express 7 port 2 (2.5G uplink) → Express 7 port 1 (1G LAN passthrough) → office TP-Link 1G (Celes, work laptop's cable) | default (main LAN) |
| 4 (2.5G, PoE) | U7 Lite | default |
| 5 (10G) | WAN, Ziply ONT | - |
| 6 (SFP+ 1) | Omada ES210X-M2 (DAC) | default |

The R7800 runs as a plain AP with DHCP off, so its clients get their address from the UCG on VLAN 2. No SSID is tagged to VLAN 2; the port does the work.

Firewall (zone-based; IoT and Default are both in the Internal zone):

- `Block IoT to Default`: IoT may not open new connections to Default. Default can reach IoT, and IoT's replies pass.
- `Block IoT to Gateway admin`: IoT may not reach the UCG on TCP 22, 80, 443. DNS, DHCP and NTP still work.
- `Block Work to home`: Work may not reach Default or IoT, in any connection state.
- `Block home to Work`: Default and IoT may not reach Work, in any connection state.
- `Block Work to Gateway admin`: Work may not reach the UCG on TCP 22, 80, 443.

The work laptop is kept apart for the employer's security policy: home devices cannot see it, and it cannot see them. mDNS is site-wide on the UCG, so service discovery may still cross VLANs; the rules above block the traffic itself. The `APC-Work` passphrase is in the UCG, not in this repo.

A separate IoT firewall zone needs a UniFi Network API key, which the MCP server does not have ([UniFi](unifi.md)). The two policies above do the same job inside the Internal zone.

Devices moved to VLAN 2 on 2026-12-21 keep their old `192.168.1.x` lease, with no gateway, until the lease runs out. Power-cycle a device to move it at once.

### Client names in the UCG

Every known client has a UCG name, so a host name change on the device does not change what the UCG shows. Hosts and computers use their host name (`hosts.toml`). Other clients are named `<kind>-<detail>` in lowercase. Set 2026-12-21 with the MCP rename tool.

| Hosts | MAC | IoT and other | MAC |
|---|---|---|---|
| `terra` | `a8:a1:59:a4:63:96` | `wyze-cam-1` | `7c:78:b2:37:9f:02` |
| `rinoa` | `bc:24:11:5e:52:23` | `wyze-unknown` (offline; last seen at the doorbell's `.106`) | `7c:78:b2:a7:08:b3` |
| `barrett` | `bc:24:11:39:96:98` | `wyze-hub` (Wi-Fi, still on main) | `2c:aa:8e:db:48:3b` |
| `aerith` | `bc:24:11:59:7c:6e` | `wyze-doorbell` | `7c:78:b2:b4:5a:8c` |
| `mog` | `bc:24:11:91:87:d2` | `wyze-bulb-1` | `7c:78:b2:90:7d:12` |
| `mog-lan2` (second NIC) | `bc:24:11:1e:56:5e` | `wyze-bulb-2` | `7c:78:b2:8f:ac:62` |
| `vincent` | `bc:24:11:de:fc:9c` | `rest-2nd-gen` | `90:38:0c:9c:a7:d8` |
| `cyan` | `0a:97:49:e3:29:8e` | `samsung-tv` | `80:0d:3f:56:42:0a` |
| `locke` | `10:7b:44:92:e5:1c` | `iot-hualistone` | `18:c8:e7:33:a6:65` |
| `valefor` | `68:1d:ef:3a:f0:75` | `printer-brother` | `ec:91:61:52:a6:33` |
| `celes` | `04:d9:f5:7c:07:ee` | `yoto-mini` | `08:a6:f7:44:bf:50` |
| `quistis`, `tidus`, `auron` | (named before) | `garmin-scale` | `90:f1:57:a5:b7:15` |
| `purrmione` | `f0:2f:74:1f:33:ea` | `kobo` | `a4:3c:d7:0f:0a:f1` |
| `spiderman` | `58:cd:c9:50:d7:9d` | `odin3` | `0e:c5:0d:54:8b:2d` |
| `vivi` | `54:ae:bc:fe:d4:b2` | `work-laptop` | `9c:67:d6:0d:f7:0f` |
| `omada` | `b8:fb:b3:4b:57:9f` | `r7800` | `b0:39:56:94:fe:63` |
| `waver` | `96:77:35:59:f2:3a` (private Wi-Fi MAC; `hosts.toml` has `74:8f:3c:bb:bb:3e`) | `pixel-10-pro` (Danny) | `be:55:31:12:00:25` |
| `relm` (tablet, main) | `a6:e9:66:95:f7:a8` on `APC`, `8e:79:32:45:9f:da` on the R7800 | `pixel-9-pro-xl-kim` | `b2:89:3e:32:93:48` on `APC`, `7e:01:64:f3:6a:1d` on the R7800 |

Also named: `yuna` (`da:72:43:ad:87:77`, `.246` on `APC`, private Wi-Fi MAC, macOS host name still `Mac`).

Not named yet: `98:e2:55:3e:3f:b5` (on IoT, unidentified) and the other phones and watches. A name sticks to one MAC, and phones use a private MAC per network, so turn that off for home SSIDs before you name them.

### Device moves still to do

Checked against the UCG client list on 2026-12-21. Tick a row off when it is done.

| Device | MAC | Now | Action |
|---|---|---|---|
| `wyze-hub` (Wi-Fi) | `2c:aa:8e:db:48:3b` | `.130`, SSID `APC` on the U7 Lite | Move to IoT: an IoT SSID, or the R7800's Wi-Fi |
| Brother printer `BRWEC916152A633` | `ec:91:61:52:a6:33` | `.86`, SSID `APC` | Move to IoT. Printing from main still works; scan-to-PC will not |
| yoto-mini | `08:a6:f7:44:bf:50` | offline, was `.223` | Move to IoT when it rejoins |
| Garmin `WINC-00-00` (scale) | `90:f1:57:a5:b7:15` | offline, was `.148` | Move to IoT when it rejoins |
| Old TP-Link | `98:48:27:d3:bf:fe` | offline since 2026-11-27 | `.105` reservation removed 2026-12-21. Forget it in the UCG UI (the MCP server cannot erase clients) |
| Old Wyze | `2c:aa:8e:da:62:2d` | offline since 2026-11-27 | Forget it in the UCG UI |
| R7800 | `b0:39:56:94:fe:63` | `192.168.2.96` | Remove the stale `.160` reservation on Default; reserve it on IoT if it needs a fixed address |
| `pixel-9-pro-xl-kim` | `7e:01:64:f3:6a:1d` | `192.168.2.10`, R7800 Wi-Fi | Back to main: forget the R7800 SSID, join `APC` |
| `relm` (tablet) | `8e:79:32:45:9f:da` | `192.168.2.31`, R7800 Wi-Fi; the IoT rule blocks its calls to main | Back to main: same |
| Work laptop `USLAM5877261514` | `9c:67:d6:0d:f7:0f` | `.42`, wired on UCG port 3 | Unplug the cable and join `APC-Work` (Work VLAN 3). No wired path: port 3 is shared with Celes |
| Unknown | `ee:da:58:44:5b:92` | `.127`, wired | Identify |
| Unknown | `9c:9d:07:62:2e:b2` | offline | Identify |

Stay on main by decision: purrmione (`f0:2f:74:1f:33:ea`), spiderman (`58:cd:c9:50:d7:9d`), the Kobo ereader (`a4:3c:d7:0f:0a:f1`).

## Hypervisors (Proxmox)

| Host | IP | Web UI | Hosts (VMs) |
|---|---|---|---|
| **Locke** | 192.168.1.188 | https://192.168.1.188:8006 | mog, vincent, barrett, aerith, garnet |
| **Valefor** | 192.168.1.119 | https://192.168.1.119:8006 | rinoa, yuffie (stopped until provisioned; see [Yuffie](yuffie.md)) |

Locke and Valefor are separate standalone Proxmox nodes.
Both accept key-based SSH as root:

```sh
ssh root@192.168.1.188
ssh root@192.168.1.119
```

The local SSH configuration selects `danny` for bare hostnames. Use the explicit root account for hypervisor access.

### VM placement

VM IDs are local to each hypervisor.

| Hypervisor | VM ID | Name | Bridges |
|---|---|---|---|
| Locke | 100 | mog | vmbr0, vmbr2, vmbr3 |
| Locke | 102 | barrett | vmbr0, vmbr3 |
| Locke | 103 | garnet | vmbr0, vmbr3 |
| Locke | 104 | vincent | vmbr0, vmbr3 |
| Locke | 105 | aerith | vmbr1, vmbr3 |
| Valefor | 100 | yuffie (stopped until provisioned) | vmbr0 |
| Valefor | 101 | rinoa | vmbr0 |

Locke's start order (`qm set <id> --startup`, set 2026-12-28): Mog first (`order=1,up=60`), Aerith 60 seconds later (`order=2`), then Barrett and Vincent (no order). Garnet does not start on boot. Shutdown runs in reverse, so Mog stops last.
Aerith also holds its Titan mount until Mog serves the share (`titanWaitForServer`, unit `wait-for-titan.service`). Plex, Jellyfin and the other units that need the mount stay queued until then. If they are down after a boot, check `journalctl -b -u wait-for-titan` first.

### Bridges and physical interfaces

| Hypervisor | Bridge | Physical port | Host address | Guest connections |
|---|---|---|---|---|
| Locke | vmbr0 | enp5s0 | 192.168.1.188/24 | Mog, Barrett, Garnet, Vincent |
| Locke | vmbr1 | enp6s0f0 | none | Aerith |
| Locke | vmbr2 | enp6s0f1 | none | Mog's second interface |
| Locke | vmbr3 | none | IPv6 link-local only | Isolated storage network: Mog, Aerith, Barrett, Vincent, Garnet |
| Valefor | vmbr0 | enp1s0 | 192.168.1.119/24 | Rinoa, Yuffie |

Both management bridges use gateway `192.168.1.1`.
Locke's bridges use untagged VLAN 1. Physical switch connections are not documented.
Valefor's management bridge MAC is `68:1d:ef:3a:f0:75`.

### Locke storage network

`vmbr3` has no physical port, so SMB between these guests stays in Locke's memory and never reaches the switch.
The guest storage interfaces have no gateway, DHCP, IPv6, or forwarding. Locke's bridge has an IPv6 link-local address. Rinoa and Terra still mount Titan over the LAN (`192.168.1.167`).

| Guest | Interface | MAC | Address | Persistence |
|---|---|---|---|---|
| mog | ens20 (net2) | BC:24:11:44:F3:4F | 10.77.0.10/24 | OMV `setEthernetIface` + `omv-salt deploy run systemd-networkd` (`/etc/netplan/20-openmediavault-ens20.yaml`) |
| aerith | ens19 (net1) | BC:24:11:5A:8B:14 | 10.77.0.20/24 | `hosts/nixos/aerith/default.nix` |
| barrett | ens19 (net1) | BC:24:11:99:82:8A | 10.77.0.30/24 | `StorageInterfaceModule` in `hosts/linux/barrett/main.py` |
| vincent | ens19 (net1) | BC:24:11:00:6C:F7 | 10.77.0.40/24 | `hosts/nixos/vincent/default.nix` |
| garnet | ens19 (net1) | BC:24:11:A9:5E:18 | 10.77.0.50/24 | systemd-networkd `/etc/systemd/network/10-mog-storage.network` and `/etc/sysctl.d/90-mog-storage.conf` |

Aerith, Barrett, and Garnet mount `//10.77.0.10/titan`. Garnet uses its existing credentials via `/etc/fstab`; `/etc/fstab.pre-mog-storage` is the pre-cutover backup. Vincent mounts only `//10.77.0.10/titan/Games`, for DGM package conversions (`hosts/nixos/vincent/titan-games.nix`). All storage NICs have `firewall=0`.

Terra, Barrett, and Aerith mount Titan with `hard` (`hard=True` in pyinfra, `titanHard` in NixOS), so writes wait and retry when Mog stops answering. The CIFS default, `soft`, drops them: in a test with a 2.5-minute outage, `cp` left a full-size file with wrong contents and failed only at close. A program that uses Titan while Mog is down hangs until Mog is back; it can still be killed.
A changed option applies only after a remount: `sudo umount /mnt/titan` with nothing using it (the automount brings it back), or a reboot. Check with `findmnt -no OPTIONS /mnt/titan | grep -w hard`.
To copy from Terra to Titan, use `titan-copy SOURCE... /mnt/titan/...`: it sends over SSH to Mog's disk, then compares checksums and fails if anything differs. It refuses names that SMB clients see garbled, such as ones with a colon (`modules/linux/programs/titan_copy/`).

Vincent's interface was configured live without restarting services; its new NixOS generation is installed for the next boot. The generation also includes other pending repository changes.
Locke's `/etc/network/interfaces` backup from before `vmbr3`: `/root/interfaces.pre-vmbr3.20261101-221322`.
Do not edit Mog's netplan by hand; OMV regenerates it and removes unmanaged files.

When `ens19` is added to a running Aerith, `nixos-rebuild switch` does not start `network-addresses-ens19.service` (it is wanted by the device, which already exists).
Start it by hand once: `sudo systemctl start network-addresses-ens19.service`. It starts on its own at boot.

Rollback a guest by pointing its Titan mount back to `//192.168.1.167/titan` and applying the change with consumers stopped. Remove that guest's storage-interface configuration and its corresponding Proxmox NIC. Keep `vmbr3` while any guest still uses it.

### Locke storage

Locke has one NVMe (VG `pve`, no free extents): `pve/root` 96 GiB (`local`: ISOs, vzdump backups), `pve/swap` 2 GiB, and the thin pool `pve/data` 370.82 GiB (`local-lvm`).
Mog's six 8 TB data disks are passed through (`backup=0`) and are not in the pool.

| VM | local-lvm disk | Discard |
|---|---|---|
| mog | 25 GiB | on |
| barrett | 40 GiB | on |
| garnet | 93 GiB | on |
| vincent | 100 GiB | on |
| aerith | 112 GiB | on |
| **Promised** | **370 GiB** (pool 370.82 GiB) | |

The pool is fully promised, not overcommitted. Rules: do not overcommit it. Before adding or growing another disk, shrink one by the same amount. If the pool alert fires, trim the guests first (`sudo fstrim -av`); a full pool stalls every VM on it.

Do not take Proxmox snapshots on `local-lvm`; they use pool space beyond the disk sizes. Use `vzdump` to `local` instead.
`locke-pool-alert.timer` (from `scripts/locke-pool-alert.sh`, installed by hand) sends a Gotify `host-alerts` message when pool data or metadata reaches 90 %.
Shrink procedure and history: [plan 002](exec-plans/active/002-locke-zero-overcommit.plan.md).

### Management access

Locke's Proxmox firewall is enabled. Its IPv4 management IPSet permits the entire `192.168.1.0/24` subnet.
The allowed management TCP ports are 22, 8006, 3128, 5900–5999, and 60000–60050.
Its IPv6 management IPSet is empty.
Valefor's Proxmox firewall is disabled; its IPv4 and IPv6 iptables policies accept traffic.

Traefik on Rinoa proxies `locke.local.solivan.dev` and `valefor.local.solivan.dev` to the hypervisors' HTTPS port 8006.
These names resolve to Rinoa, not to the hypervisors. Direct hypervisor SSH uses the addresses listed above.
Neither Traefik management route has an IP allowlist. Traefik's global `serversTransport.insecureSkipVerify` value is `true`.
Cloudflare tunnel ingress configuration resides outside this repository.

## VMs and physical NixOS hosts

| Host | IP | Role | Runs on |
|---|---|---|---|
| **rinoa** | 192.168.1.110 | Docker host: **Traefik reverse proxy**, Forgejo, Prowlarr, Sportarr, Seerr, CrowdSec, Obsidian LiveSync, BookOrbit, DGM package server (nginx 8088, Titan `Games` read-only over the LAN), Loki (3100, push only) and Grafana (3000) for [central logging](logging.md) | Valefor |
| **mog** | 192.168.1.167 | SMB file server | Locke |
| **vincent** | 192.168.1.185 | Linux Forgejo CI runners ([forgejo-runners.md](forgejo-runners.md)), Uptime Kuma (3001), Gotify (8070), UniFi syslog (UDP 514) for [central logging](logging.md) | Locke |
| **garnet** | 192.168.1.133 | Ubuntu VM, Titan client | Locke |
| **barrett** | 192.168.1.112 (reserved) | VPN torrent server (qBittorrent + NordVPN) | Locke |
| **aerith** | 192.168.1.118 | Plex (Docker, 32400), Jellyfin (8096), Sonarr (8989), Sonarr Anime (8990), Radarr (7878), Bazarr (6767), Recyclarr, Watchtower, download sweeper | Locke (VM 105) |
| **terra** | 192.168.1.111 (ethernet `enp4s0`, DHCP; previously 192.168.1.173 on Wi-Fi, MAC `8c:86:dd:77:63:28`) | Central remote development PC and GPU host (AMD Radeon AI PRO R9700): LLM inference, Hermes, OpenRig. Ubuntu, pyinfra-managed | bare metal, not a VM |
| **tidus** | 192.168.1.159 | NixOS Linux development PC (Dell Latitude 7420, Hyprland) | bare metal |
| **quistis** (formerly cloud; see [quistis.md](quistis.md#rename-from-cloud)) | 192.168.1.51 (wired Ethernet) | Windows Forgejo CI runner; runs Windows in Docker. Debian 13 | bare metal (laptop, i7-1165G7, 16 GB) |
| **auron** | 192.168.1.76 (DHCP reservation, `auron`) | macOS Forgejo CI runner and Mac-only agent lane. Mac mini M1, 8 GB | bare metal |
| **waver** | 192.168.1.162 (DHCP, Wi-Fi) | Danny's MacBook Pro M1 (16 GB): thin client for remote sessions | bare metal |
| **celes** | 192.168.1.105 | Danny's Windows desktop (WSL). Not managed by this repo; agents do not reach it | bare metal |

Barrett's `ens18` has `192.168.1.112`. Its former `192.168.1.117` address no longer responds.
The UCG reserves `192.168.1.112` for Barrett's MAC `bc:24:11:39:96:98`.
The repository's `IfupdownNetworkModule` configures ifupdown/dhcpcd and excludes the interface from NetworkManager management.

### SABnzbd on Barrett

Deploy SABnzbd with the full host configuration: `just barrett`.
The deployment enables NordVPN's kill switch and retains LAN discovery.
SABnzbd starts only after Titan mounts and NordVPN reports a connected tunnel
with the kill switch enabled. Failed pre-start checks retry every 15 seconds;
a failed mount dependency requires restoring the mount and restarting SABnzbd.

The web UI listens at `http://192.168.1.112:8080`.
Rinoa's Traefik routes `https://usenet.local.solivan.dev` to this address,
restricted to LAN and Tailscale clients. DNS points the hostname to Rinoa
(`192.168.1.110`). The proxy sends the backend host header for SABnzbd's
hostname validation; the SABnzbd web login still applies.
The deployment allowlists TCP port 8080 in NordVPN and permits incoming UFW
connections from `192.168.1.0/24` on `ens18`. The Usenet connection on port 563
continues through the VPN. LAN discovery alone does not replace these rules.
Create its encrypted credentials before deployment:

```sh
mkdir -p hosts/linux/barrett/secrets
SOPS_AGE_KEY_FILE="$HOME/.config/sops/age/keys.txt" sops hosts/linux/barrett/secrets/sabnzbd.yaml
```

Replace the editor's sample contents with these fields and your real values:

```yaml
web_username: danny
web_password: "your chosen SABnzbd web password"
newshosting_username: "your Newshosting service username"
newshosting_password: "your Newshosting service password"
```

SOPS encrypts this file using the personal age key. Commit only the encrypted
file. The deployment copies it to `/etc/sabnzbd/secrets.yaml` with mode `0600`.
At each service start, a root helper decrypts it in memory using Barrett's
existing `/home/danny/.config/sops/age/keys.txt` and applies the credentials.
Newshosting uses `news.newshosting.com`, port `563`, SSL, and certificate validation.
SABnzbd needs its credentials in its private `/var/lib/sabnzbd/sabnzbd.ini` file.
That file has mode `0600`; the state directory has mode `0700`.
Other settings, API keys, and queue state persist across deployments.
Change managed credentials through SOPS, then run `just barrett` again.
Web UI edits to managed credentials are replaced on the next service start.

Incomplete and complete downloads use `/mnt/titan/downloads/usenet/incomplete`
and `/mnt/titan/downloads/usenet/complete`. Both use Titan to avoid filling
Barrett's 40 GiB system disk. Each has a 5 GiB free-space threshold.
The initial categories are `sonarr`, `sonarr-anime`, and `radarr`.
Use the matching category when adding SABnzbd to each arr application.
The apps can access the reported `/mnt/titan/downloads` paths directly.
Add NZB.life separately in Prowlarr; provider and indexer credentials stay out of Git.

After deployment, check `systemctl status sabnzbdplus` and `nordvpn settings`.
To check the kill switch during a maintenance window, disconnect NordVPN and
confirm a new public request fails (`curl --max-time 10 https://example.com`),
then reconnect with `nordvpn connect p2p`. LAN access should remain available.
This interrupts Barrett's downloads. A successful request while disconnected
means the VPN protection needs investigation before downloading.

## Remote access through Tailscale

Rinoa uses hosted Tailscale and advertises `192.168.1.0/24` as a subnet route.
The configuration enables forwarding and preserves Rinoa's existing DNS resolver.
Other LAN devices do not need a Tailscale client.
Headscale is removed because the Cloudflare Tunnel path cannot carry its control protocol.

After deployment:

1. On Rinoa, run `sudo tailscale up --login-server=https://controlplane.tailscale.com --advertise-routes=192.168.1.0/24 --accept-dns=false` and open the login URL.
2. Sign in with the account that you will use on the phone.
   For an existing enrollment, restore these settings with `sudo tailscale set --advertise-routes=192.168.1.0/24 --accept-dns=false`.
3. In the [Tailscale admin console](https://login.tailscale.com/admin/machines), approve Rinoa's `192.168.1.0/24` subnet route.
4. Review the tailnet access policy. Permit only the users, LAN addresses, and ports that need remote access.
5. In the DNS settings, add `100.119.130.39` (Rinoa's Tailscale IP) as a restricted nameserver for `local.solivan.dev`. Rinoa's dnsmasq answers every `*.local.solivan.dev` name with that IP, so clients on a network that overlaps `192.168.1.0/24` still reach Traefik. Pi-hole keeps serving LAN clients.
6. Permit those clients to reach Pi-hole on UDP and TCP port 53 in the tailnet policy.
7. On the phone, sign in to hosted Tailscale. Remove the old custom Headscale server selection.
8. Disable phone Wi-Fi and open a permitted LAN service to verify remote access.

Host names over the tailnet:

- `*.local.solivan.dev`: Tailscale split DNS sends these to Rinoa's dnsmasq (step 5).
  A browser with its own secure DNS (DNS over HTTPS) skips the system resolver
  and cannot resolve them; turn that setting off or exempt the domain.
- Bare machine names (`ssh vincent`): Pi-hole is LAN-only, so these come from SSH
  config instead. `lib/hosts.toml` lists each machine's LAN IP and MAC, and the
  Home Manager SSH module writes a `Host` block for each. The same file drives
  the UCG's DHCP reservations, with a daily drift check: [unifi.md](unifi.md). `sshj <host>` (ProxyJump through Rinoa) also works for any name
  Pi-hole knows.

This configuration does not advertise an exit node or enable Tailscale SSH.
Rinoa must remain online for subnet access.
No router port forwarding or public VPN hostname is required.
Authentication state persists in `/var/lib/tailscale` across rebuilds and reboots.
For an unattended router, disable device key expiry in the admin console and review this choice periodically.

The old `hs.solivan.dev` DNS record and Cloudflare Tunnel ingress must be removed in Cloudflare.
Cloudflare Tunnel ingress is managed outside this repository.
Old Headscale data remains on disk for recovery. It is not used by Tailscale.
Terra's next deployment uses hosted Tailscale and requires its own enrollment.

## Logging ports

All agents push to Loki on Rinoa. See [logging.md](logging.md).

| Port | Host | Who may connect |
|---|---|---|
| TCP 3100 (Loki push and `/ready` through nginx; queries get 403) | Rinoa `192.168.1.110` | `192.168.1.0/24` (host firewall) |
| TCP 3101 (Loki itself, queries) | Rinoa | loopback only (Grafana) |
| TCP 3000 (Grafana) | Rinoa | `192.168.1.0/24` and Rinoa's Docker networks; users go through `https://grafana.local.solivan.dev` on Rinoa |
| UDP 514 (syslog) | Vincent | the UniFi gateway `192.168.1.1` only |
| TCP 12345 (Alloy UI, `/-/ready`) | every agent | loopback only |

## Reverse proxy dependency

Rinoa runs Traefik, which fronts the routed `*.local.solivan.dev` and `*.solivan.dev` services (see [Docker](docker.md)).
These routes depend on Rinoa and its hypervisor, Valefor, even when the backend runs on another host.
Direct backend connections use the backend's own IP address and service port.

## Terra network connection

Terra connects over its wired interface, `enp4s0` (`192.168.1.111`). Its USB `rtw88_8822bu` Wi-Fi adapter is no longer used, and the Wi-Fi watchdog that reloaded its driver is removed.

## Traffic paths and Suricata visibility

Live route and packet checks on 2026-10-24 showed these paths, with storage updates recorded later:

| Traffic | Path |
|---|---|
| Ordinary internet access | Client → UCG Fiber (`192.168.1.1`) → internet |
| Public services through Cloudflare Tunnel | Rinoa establishes outbound UDP 7844 connections to Cloudflare, which carries incoming service requests to Traefik's `tunnel` entryPoint ([security](security.md#cloudflare-tunnel-and-crowdsec)) |
| Reverse proxy | Rinoa Traefik → Docker backend or another LAN host |
| Barrett internet access | Policy routing table 205 → `nordlynx` → NordVPN server, through the UCG |
| Barrett LAN access | `ens18` → LAN destination, outside `nordlynx` |
| Aerith, Barrett, and Garnet storage access | `10.77.0.20`/`.30`/`.50` → Mog `10.77.0.10` over SMB (TCP 445) on `vmbr3`; no physical NIC |
| Rinoa and Terra storage access | LAN → Mog `192.168.1.167` over SMB (TCP 445) |

Barrett used NordVPN endpoint `103.219.20.242` during this check. The endpoint can change.
The qBittorrent backend responded at `192.168.1.112:8112`. The old `.117:8112` backend timed out.
Terra reported Tailscale logged out. Headscale reported no registered nodes at the time of the check.

Rinoa has one virtual interface, `ens18`, attached to Valefor's `vmbr0` through its VM firewall bridge.
Valefor has one active physical Ethernet interface, `enp1s0`.
Neither Valefor's uplink nor Rinoa's VM interface received a controlled Terra-to-internet ICMP test.
Some unrelated SMB packets reached Valefor, but this does not establish complete traffic visibility.

Rinoa's active Suricata configuration monitors its own `ens18` traffic only.
The implemented [distributed security stack](security.md) selects central services on Vincent and local sensors on both VMs.
Each sensor needs mirrored traffic from its own hypervisor for wider coverage.
A switch mirror port must receive both traffic directions and connect to a dedicated capture interface for the local sensor VM.
The capture interface must have no IP address, default route, or forwarding role.
Mirroring the router uplink covers routed internet traffic. LAN-to-LAN traffic needs the relevant switch ports mirrored too.
Wi-Fi traffic switched within an access point (the R7800 on IoT VLAN 2, or a UniFi AP) never crosses the UCG and needs capture at that AP.
The gateway at the time of this check (the R7800, since replaced by the UCG) refused SSH. Switch models and physical port connections remain unknown.

Both sensor VMs must run Suricata passively. It must preserve routing, VPN interfaces, NAT, and firewall rules.
Encrypted HTTPS and VPN payloads remain encrypted at the sensor.


## One-time Proxmox capture setup

**Status: not applied.** Neither hypervisor has a capture NIC or mirror feed configured.
These are native Proxmox networking settings, performed once and documented here after application.
The guest security services remain managed through Nix.
No security application or agent runs directly on a hypervisor.

Before changes, save each VM configuration, bridge/firewall topology, and existing `tc` filters.
Preserve every existing bridge, production NIC, management address, default route, and unrelated filter.
Locke's three physical ports are all in use. Do not pass them through to Vincent.

Add an isolated virtual capture NIC to Vincent VM 104 and Rinoa VM 101.
Keep each capture link disconnected until guest DHCP, addressing, and forwarding are disabled.
Use the package's `captureInterfaces` option for the actual guest NIC name.
Block capture-NIC egress into production at the hypervisor too.

Mirror packet copies from both directions of the selected physical and guest paths.
Use native `tc mirred ... mirror` settings; never redirect production packets through a sensor.
Include guest paths that remain inside a bridge, including any Proxmox firewall bridges.
Exclude capture destinations from mirror sources to prevent loops and duplicate feeds.
Preserve unrelated qdiscs and filters.

Native persistence must restore owned filters after boot and VM tap recreation.
Before application, record the exact persistence mechanism and its owned rollback commands.
A sensor outage must leave production traffic flowing normally.

Record these values here when the settings are applied:

| Setting | Locke / Vincent | Valefor / Rinoa |
|---|---|---|
| Added VM NIC ID and MAC | Pending | Pending |
| Guest capture interface | Pending | Pending |
| Isolated capture bridge/tap | Pending | Pending |
| Physical sources | enp5s0, enp6s0f0, enp6s0f1 | enp1s0 |
| Guest sources and directions | Pending | Pending |
| Owned filter handles/priorities | Pending | Pending |
| Persistence configuration | Pending | Pending |
| Backup and exact rollback commands | Pending | Pending |
| Bidirectional packet and egress-isolation checks | Pending | Pending |
| Tap recreation and boot persistence checks | Pending | Pending |

Check mirror counters and bounded packet samples before claiming coverage.
Check addresslessness, blocked capture egress, VPN access, storage, and reverse-proxy access.
Check tap recreation on isolated temporary interfaces first.
Observe production reboot persistence during normal maintenance; do not reboot working hypervisors solely for this check.
Remove only owned settings during rollback.

| Coverage path | Current evidence |
|---|---|
| Sensor VM's own interface | Controlled packet detection passed on Terra; both production stacks healthy |
| Same-hypervisor guest traffic | No mirror configured |
| Hypervisor physical ports | No mirror configured |
| Other LAN clients and ordinary internet traffic | Router/switch feed required |

A router/switch feed is separate from these Proxmox settings.
Switch models and physical port connections still need identification before designing that feed.
