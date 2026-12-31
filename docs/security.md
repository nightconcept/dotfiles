# Distributed security stack

The shared Nix module manages Suricata, EveBox, Wazuh, and a Gotify notification bridge.
It reuses Vincent and Rinoa. Gotify and CrowdSec have separate lifecycles.
No security application runs on a Proxmox host.

## Current state

The package is implemented and tested on Terra. Both host declarations enable it on future rebuilds.
Vincent has six healthy security containers. Rinoa has four healthy sensor containers and reports to Vincent.
Proxmox traffic mirrors are pending.
The superseded Rinoa prototype snapshot must not be activated.

| Host | Role | Services |
|---|---|---|
| Vincent, `192.168.1.185`, Locke VM 104 | Central | Suricata, EveBox, Wazuh manager/indexer/dashboard, notification bridge |
| Rinoa, `192.168.1.110`, Valefor VM 101 | Sensor | Suricata, EveBox forwarder, Wazuh agent, notification bridge |

Each sensor initially monitors its own `ens18` interface.
Wazuh collects Suricata EVE records. Full guest filesystem and system-log monitoring requires additional agent configuration.
CrowdSec protects selected Traefik routes on Rinoa. It remains outside this package.
Suricata is passive. Wazuh active response is disabled. Neither changes VPN routing or blocks traffic.

## Nix configuration

The Docker module imports `containers/security-stack/default.nix`.
Vincent already selects this configuration:

```nix
modules.nixos.docker.containers.security-stack = {
  enable = true;
  role = "central";
  interfaces = [ "ens18" ];
  sensors = [ "rinoa" ];
};
```

Rinoa already selects this configuration:

```nix
modules.nixos.docker.containers.security-stack = {
  enable = true;
  role = "sensor";
  interfaces = [ "ens18" ];
  serverAddress = "192.168.1.185";
};
```

The default retention is three days. The module generates credentials and certificates at first startup.
These files stay outside the Nix store. The Gotify token comes from encrypted `modules/nixos/security/sops/suricata.yaml`.
Both guests need their existing SOPS age identity available at activation.

## Enable Vincent first

Use the updated repository checkout on Vincent. Guest activation requires interactive sudo authentication.
A package build does not replace the full host rebuild.

```sh
sudo nixos-rebuild build --flake 'path:.#vincent'
sudo nixos-rebuild switch --flake 'path:.#vincent'
sudo systemctl status docker-container-security-stack.service --no-pager
sudo docker compose --project-directory /var/lib/docker-containers/security-stack ps
```

The first startup downloads container images and can take several minutes.
The runtime directory is `/var/lib/docker-containers/security-stack`, owned by root with mode `0700`.
Vincent exports Rinoa's enrollment files under `enrollment/rinoa/`.

## Copy Rinoa's enrollment files once

Run these commands from your normal SSH account on Vincent.
The temporary archive contains credentials. Keep its permissions private.

```sh
umask 077
enrollment_archive=$(mktemp /tmp/rinoa-security.XXXXXX)
sudo tar -C /var/lib/docker-containers/security-stack/enrollment/rinoa -czf "$enrollment_archive" .
sudo chown "$(id -u):$(id -g)" "$enrollment_archive"
scp "$enrollment_archive" rinoa:/home/danny/rinoa-security-enrollment.tar.gz
rm "$enrollment_archive"
ssh -t rinoa
```

Then run these commands on Rinoa:

```sh
sudo install -d -m 0700 /var/lib/docker-containers/security-stack/enrollment
sudo tar -xzf /home/danny/rinoa-security-enrollment.tar.gz -C /var/lib/docker-containers/security-stack/enrollment
sudo chown -R root:root /var/lib/docker-containers/security-stack/enrollment
sudo chmod 0600 /var/lib/docker-containers/security-stack/enrollment/evebox.key /var/lib/docker-containers/security-stack/enrollment/wazuh.password
rm /home/danny/rinoa-security-enrollment.tar.gz
```

The module makes the public CA certificate readable by the Wazuh agent.
It preserves the EveBox key, enrollment password, and agent state across restarts.

## Enable the proxy route and Rinoa

Add a Pi-hole DNS record: `evebox.local.solivan.dev` → `192.168.1.110`.
The Rinoa configuration includes an authenticated EveBox route through Traefik's existing HTTPS and trusted-client middleware.
The sensor uses that HTTPS route to send events to Vincent.

From the updated repository checkout on Rinoa:

```sh
sudo nixos-rebuild build --flake 'path:.#rinoa'
sudo nixos-rebuild switch --flake 'path:.#rinoa'
sudo systemctl status docker-container-security-stack.service --no-pager
sudo docker compose --project-directory /var/lib/docker-containers/security-stack ps
sudo docker exec crowdsec cscli metrics show acquisition
```

This full rebuild applies the CrowdSec log-volume and trusted-network fixes.
Live checks on Rinoa show Traefik log acquisition and an active bouncer.
It preserves separate CrowdSec operation for Traefik. Cloudflare client attribution is fixed in configuration, pending deploy: see [Cloudflare Tunnel and CrowdSec](#cloudflare-tunnel-and-crowdsec).
See [CrowdSec configuration](docker.md#crowdsec-on-rinoa).

| Interface | Address | Login |
|---|---|---|
| EveBox | `https://evebox.local.solivan.dev` | `admin`, `EVEBOX_PASSWORD` |
| Wazuh dashboard | `https://192.168.1.185:5601` | `admin`, `INDEXER_PASSWORD` |

Read the passwords privately with `sudoedit /var/lib/docker-containers/security-stack/credentials.json` on Vincent.
Do not copy credentials into tickets, command arguments, or logs.
The Wazuh dashboard uses the package's private CA. Import `enrollment/root-ca.pem` into the appropriate client trust store.
Wazuh agent transport and enrollment use ports 1514 and 1515 on Vincent's LAN address.
The indexer and manager API remain inside the Docker network.
EveBox's backend port 5636 listens on Vincent's trusted LAN address behind Traefik.

## Cloudflare Tunnel and CrowdSec

**Status: fixed in configuration, pending deploy** (branch `fix/rinoa-tunnel-crowdsec`, 2026-12-21).

### The fault

Every public hostname pointed cloudflared at `https://<name>.local.solivan.dev`. That name resolves to
Rinoa's LAN address, so the request looped back through docker-proxy and reached Traefik from the
`proxy` bridge gateway `172.18.0.1`. Traefik drops `X-Forwarded-For` from an untrusted source, so the
access log, CrowdSec and the bouncer all saw `172.18.0.1`. CrowdSec whitelists private addresses, so it
never made a decision about a tunnel client. In the last 100k access-log lines `172.18.0.1` was the only
Docker-side client (80,874 lines: Forgejo 58,937, EveBox 19,522, the public routers the rest).
LAN clients keep their real `192.168.1.x` address. `ipStrategy` cannot help: the real address is
already gone when the request arrives.

### The design

- Traefik has a fourth entryPoint, `tunnel` (`:8443`). It is not published on the host. cloudflared
  reaches it as `https://traefik:8443` on the `proxy` network.
- `tunnel` trusts forwarded headers only from cloudflared, pinned at `172.18.255.200` in
  `cloudflare-tunnel/docker-compose.yml`. Docker assigns proxy addresses from `172.18.0.2` upwards.
- `tunnel` runs `crowdsec-bouncer@docker` on every request, so a public router cannot skip it. Routers
  that also list the bouncer call it twice on this entryPoint. That is harmless.
- A router is public only if its entryPoints include `tunnel`: vaultwarden, jellyfin, audiobookshelf,
  forgejo, zotero, opengist, seerr, bookorbit, obsidian-livesync, starways, git-pages and artifacts.
  A tunnel request for any other router gets 404. obsidian-livesync's `/_utils` (Fauxton) is denied
  on `tunnel` for either Host name.
- Bouncer `TRUSTED_PROXIES=172.18.0.0/16` (was unset, which means `0.0.0.0/0`). The bouncer takes the
  client from `X-Forwarded-For`, skipping trusted hops from the right. Its peer is Traefik, which has
  no fixed address, and Traefik appends cloudflared's address. So "tunnel IP plus gateway" would not
  trust Traefik, and every lookup would name Traefik. The proxy /16 holds only our containers. Traefik
  strips client-supplied forwarded headers on `https`, and Cloudflare appends the real client last on
  `tunnel`, so a client-supplied `X-Forwarded-For` can no longer choose the address that is checked.
- `default-whitelist` (`secured@file`) uses `ipAllowList`. `172.16.0.0/12` is replaced by
  `172.18.0.1/32`: Rinoa reaching its own published ports (EveBox forwarding, health checks).

### Cloudflare settings per hostname

The Host header stays as the public name (cloudflared forwards the visitor's Host unless
`httpHostHeader` is set). Every public router already matches that name. `originServerName` is
required: it is the TLS SNI, and Traefik's certificate is `*.local.solivan.dev`.

Leave **HTTP Host Header** empty. Setting it to the `.local` name would also work for most routers,
but it would change three things: the apps would see the LAN name in Host and could build links with
it, artifacts in public mode (`Host(artifacts.solivan.dev)` only) would 404, and git-pages and
artifacts would become public through the tunnel before `public = true` is set.

Zero Trust → Networks → Tunnels → Rinoa's tunnel → Public hostnames. For each row, set Service and
Origin configuration → TLS → Origin Server Name. Leave **No TLS Verify** off.

| Public hostname | Service | Origin Server Name | HTTP Host Header | Note |
|---|---|---|---|---|
| `vaultwarden.solivan.dev` | `https://traefik:8443` | `vaultwarden.local.solivan.dev` | empty | |
| `jellyfin.solivan.dev` | `https://traefik:8443` | `jellyfin.local.solivan.dev` | empty | Router in `config.yml`, backend on Aerith |
| `audiobookshelf.solivan.dev` | `https://traefik:8443` | `audiobookshelf.local.solivan.dev` | empty | |
| `forge.solivan.dev` | `https://traefik:8443` | `forge.local.solivan.dev` | empty | Runners use this name (see risks) |
| `zotero.solivan.dev` | `https://traefik:8443` | `zotero.local.solivan.dev` | empty | |
| `gist.solivan.dev` | `https://traefik:8443` | `gist.local.solivan.dev` | empty | |
| `requests.solivan.dev` | `https://traefik:8443` | `requests.local.solivan.dev` | empty | Seerr |
| `books.solivan.dev` | `https://traefik:8443` | `books.local.solivan.dev` | empty | BookOrbit |
| `obsidian-db.solivan.dev` | `https://traefik:8443` | `obsidian-db.local.solivan.dev` | empty | `/_utils` denied |
| `starways.solivan.dev` | `https://traefik:8443` | `starways.local.solivan.dev` | empty | Router in `config.yml` |
| `sites.solivan.dev` | `https://traefik:8443` | `sites.local.solivan.dev` | empty | 404 until `git-pages.public = true` |
| `artifacts.solivan.dev` | `https://traefik:8443` | `artifacts.local.solivan.dev` | empty | 404 until `artifacts.public = true` |
| `linkwarden.solivan.dev` | `https://traefik:8443` | `linkwarden.local.solivan.dev` | empty | Public since 2026-12-21 (bouncer; `NEXTAUTH_URL` is the public name) |
| `hs.solivan.dev` | delete | | | Headscale is removed ([network](network.md)) |

`events.solivan.dev` is not in the tunnel yet. When added, it goes straight to `http://events:8080`
([Docker](docker.md)) and is not covered by this section.

### Decisions for Danny

- **Linkwarden** is public (decided 2026-12-21): `tunnel`, both Host names, the bouncer.
- **Home WAN address:** the Linux runners on Vincent now poll `forge.local.solivan.dev`
  (`instanceUrl`; existing `.runner` files are rewritten at start). Job steps still clone through
  Forgejo's public `ROOT_URL`, and LAN clients that open public names also arrive as the home WAN
  address, so a CrowdSec ban on it would still hurt. Watch for it in `cscli decisions list`.

### One-time clean-up of the old access log

The access log was 15.4 GB before rotation was added. The code does not delete it. Truncate it once,
on Rinoa, soon after the deploy. Otherwise the first rotation copies all 15 GB. Truncating keeps the
inode, so Traefik and CrowdSec carry on. To keep the last two weeks, take the first command too:

```sh
sudo sh -c 'tail -c 1G /var/lib/docker/volumes/traefik_traefik-logs/_data/access.log | gzip > /var/lib/docker/volumes/traefik_traefik-logs/_data/access.log.pre-rotation.gz'   # optional; delete it later by hand
sudo truncate -s 0 /var/lib/docker/volumes/traefik_traefik-logs/_data/access.log
```

From then on, logrotate rotates `access.log` and `traefik.log` daily with `copytruncate`. It keeps 14
compressed copies (`access.log.N.gz`). CrowdSec reads only `access.log`.

### Deploy and verify

1. **Deploy.** `flake-rebuild rinoa`. Traefik, cloudflared, CrowdSec and the bouncer restart, and
   ddclient stops. Nothing changes for tunnel users yet: the old hostnames still reach the `https`
   entryPoint. Check that `docker inspect -f '{{.NetworkSettings.Networks.proxy.IPAddress}}' cloudflare-tunnel`
   prints `172.18.255.200`. Check the entryPoint from Rinoa: the host is an untrusted source, so the
   log must show `172.18.0.1`, not the spoofed address:

   ```sh
   T=$(docker inspect -f '{{.NetworkSettings.Networks.proxy.IPAddress}}' traefik)
   curl -s -o /dev/null -w '%{http_code}\n' --resolve gist.local.solivan.dev:8443:$T -H 'X-Forwarded-For: 203.0.113.9' https://gist.local.solivan.dev:8443/healthcheck   # 200
   docker exec traefik tail -n 3 /var/log/traefik/access.log
   ```

   `flake-rebuild vincent` applies Gotify's log level (independent of this cutover).
2. **Cloudflare, one hostname at a time.** Start with a low-risk one (`gist`), using the table above.
   Load it, then move on. Do `vaultwarden` and `forge` last.
3. **Real client address.** With a phone on mobile data (Wi-Fi off), open the hostname. Check that
   the access log shows the carrier address and a `<router>@docker`/`@file` router, not `172.18.0.1`.
   Find the phone's address from the phone, or with `docker exec traefik tail -n 20 /var/log/traefik/access.log`.
4. **CrowdSec parses it.** `docker exec crowdsec cscli metrics show acquisition`: the
   `/var/log/traefik/access.log` row's lines read and parsed rise, and lines poured to buckets is no
   longer zero.
5. **Bans work.** `docker exec crowdsec cscli decisions add --ip <phone IP> --duration 5m --reason test`.
   The phone now gets 403, and the bouncer logs a warn line for it (`docker logs --tail 5 crowdsec-bouncer-traefik`).
   Remove the ban with `docker exec crowdsec cscli decisions delete --ip <phone IP>`. A carrier address can be
   shared (CGNAT), so keep the duration short.
6. **LAN-only routes stay closed.** A LAN-only router through `tunnel` gives 404:

   ```sh
   T=$(docker inspect -f '{{.NetworkSettings.Networks.proxy.IPAddress}}' traefik)
   curl -sk -o /dev/null -w '%{http_code}\n' --resolve sonarr.local.solivan.dev:8443:$T https://sonarr.local.solivan.dev:8443/   # 404
   curl -sk -o /dev/null -w '%{http_code}\n' --resolve obsidian-db.local.solivan.dev:8443:$T https://obsidian-db.local.solivan.dev:8443/_utils/   # 403
   ```

   From the phone, `https://linkwarden.solivan.dev/` loads Linkwarden's login.
7. **LAN and Tailscale still work.** From a LAN client, open `https://evebox.local.solivan.dev`, a
   `secured@file` route such as `https://budget.local.solivan.dev`, and a public service's `.local` name.
   Repeat from a Tailscale client on mobile data. Check `docker exec traefik tail -n 50 /var/log/traefik/access.log`
   for 403s from `172.18.0.1` (EveBox forwarding). Rinoa's health gate must pass:
   `systemctl status docker-services-ready docker-services-health --no-pager`.
8. **Rollback.** Per hostname, in Cloudflare: set Service back to `https://<name>.local.solivan.dev`
   and clear Origin Server Name. That path still works after the deploy. For the whole change:
   `sudo nixos-rebuild switch --rollback` on Rinoa, or `flake-rebuild rinoa` from the previous commit.
   Undo the Cloudflare changes first: the old configuration has no `tunnel` entryPoint.

### Residual risks

- If the bouncer container is gone, `crowdsec-bouncer@docker` no longer exists, and every router on
  `tunnel` fails to build (404). If CrowdSec is down, forwardAuth errors. Either way the public names
  fail closed; LAN names without the bouncer keep working.
- A client can still send its own `X-Forwarded-For`. Cloudflare appends the real address, so the
  bouncer checks the right one. Traefik's access log, however, records the whole list, and CrowdSec
  cannot parse that line. Such a client is not detected, though a ban on its real address still applies.
- The pinned address depends on the `proxy` network staying `172.18.0.0/16`. `docker-network-proxy`
  creates it without `--subnet`. If it is ever recreated on another subnet, update `traefik.yml` and
  the cloudflared compose file together.

## Egress watch

**Status: built, pending deploy. Learn mode from the first deploy (planned 2026-12-21).**

Suricata on `ens18` sees traffic after Docker's NAT, so it cannot tell which container made a
connection. Egress watch can. Falco (modern eBPF probe, container plugin) loads one rule
(`falco_egress_rules.yaml`): every successful outbound `connect()` from a container, except to
loopback and Docker's `172.16.0.0/12` bridges. Falco's stock rules are not loaded.
`egress_baseline.py` tails Falco's JSON file and keys each connection on the **image
repository** (not the container ID or tag) and the destination `ip:port/proto`.

| Host | How | Allowlist | Wazuh |
|---|---|---|---|
| Rinoa | `modules.nixos.services.egressWatch` | `hosts/nixos/rinoa/egress-allowlist.toml` | agent forwards to Vincent |
| Vincent | same | `hosts/nixos/vincent/egress-allowlist.toml` | manager reads it locally |
| Aerith | same | `hosts/nixos/aerith/egress-allowlist.toml` | none: events file only |
| Terra | `modules/linux/services/egress_watch.py` | `hosts/linux/terra/egress-allowlist.toml` | none: events file only |
| Quistis | same, **untested** (offline when added) | `hosts/linux/quistis/egress-allowlist.toml` | none |

Every host also loads `modules/nixos/services/egress-watch/allowlist-common.toml`: Watchtower's
registries (docker.io, ghcr.io, lscr.io, quay.io and the Forgejo registries), cloudflared's tunnel
edge (`198.41.192.0/24`, `198.41.200.0/24` and the IPv6 ranges, TCP and UDP 7844) and its API,
Tailscale's control plane and DERP relays, and the `docker` image (forgejo-dind) with every
destination.

### Modes

- **learn** (default): each new (image, destination) pair that the allowlist does not cover is
  written to `/var/lib/egress-watch/state.json` and as a `learned` event. Nothing goes to Gotify.
- **enforce**: a pair outside the allowlist writes a `new_destination` event and sends a Gotify
  message, at most once per (image, destination) per day. A failed send is retried every poll.
  Learning continues, so the export still works.

### The learn period

1. Deploy (order below). Leave every host in learn mode for **four weeks**, until about 2027-01-18.
   Containers that run monthly or rarely (renewals, updates) need the time.
2. On each host, `sudo egress-watch-export > /tmp/<host>-egress.toml`. It prints the learned pairs
   the allowlist does not cover yet, as `[[allow]]` tables grouped by image and port, with the name
   Falco saw, the connect count and the last day seen.
3. Review before you commit. Delete anything you cannot explain. Widen a service that clearly uses
   a CDN or cloud range to a name (`api.example.com`) or a CIDR, and limit `ports`. Paste the result
   into the host's `egress-allowlist.toml`.
4. Set `mode = "enforce"` in the host's `egressWatch` block (terra:
   `EgressWatchModule(host="terra", mode="enforce")`). Commit and `flake-rebuild <host>`.

Allowlist tables: `image` (repository glob or list; `docker.io/` and `library/` are dropped, so
`postgres` matches `docker.io/library/postgres`), `dest` (list of `"*"`, an IP, a CIDR, an exact
name or `"*.suffix"`), and optional `ports`, `proto` and `note`. The watcher resolves exact names
every 10 minutes (and on a miss, at most once a minute) and keeps each address for 7 days. A
`*.suffix` name matches only a name the watcher knows for the address: Falco rarely has one, so
it mostly works through an exact name in the same file. Prefer exact names and CIDRs. A typo in a
key or destination stops the service at start, so a bad allowlist fails loudly.

### Secrets and deploy order

- Learn mode needs no secret. Enforce mode on NixOS declares `egress-watch-gotify-token` from the
  existing `gotify_token` in `modules/nixos/security/sops/suricata.yaml`, so reports come from the
  Suricata Gotify application. For a separate application, add a key to that file and point
  `sops.secrets.egress-watch-gotify-token.key` at it. On terra (and quistis) create
  `/etc/egress-watch/gotify.token` by hand (mode 600, root), as for titan-backup. Without it, enforce
  mode writes events only.
- Order: Vincent first (the manager loads the Wazuh rules, and a restart of the security stack
  applies the Suricata disable list), then Rinoa, then Aerith, then terra (`just terra`). Each
  rebuild on Vincent and Rinoa restarts that host's security stack once (new mounts).
- Check: `systemctl status falco egress-watch` (terra: `egress-watch-falco egress-watch`), then
  `sudo tail -n 3 /var/log/falco/egress.json` and `jq . /var/log/egress-watch/events.json`.

### Reading events

- File: `/var/log/egress-watch/events.json`, one JSON object per line (`egress_watch` is
  `learned` or `new_destination`, plus `image`, `container`, `process`, `dest_ip`, `dest_port`,
  `proto`, `server_name`). It rotates at 10 MB to `events.json.1`. Example:
  `jq -r 'select(.egress_watch=="new_destination") | "\(.timestamp) \(.image) \(.dest_ip):\(.dest_port)"' /var/log/egress-watch/events.json`.
- Wazuh (Rinoa, Vincent): rule 100700 (level 3) for any event, 100701 (level 10) for
  `new_destination`; group `egress_watch`. Search `rule.groups:egress_watch` in the dashboard.
- Gotify (enforce only): title "Egress: new destination on <host>".
- Falco's own file (`/var/log/falco/egress.json`) holds every connect. The watcher truncates it
  after reading 64 MB.

### Limits and risks

- **Blind spots.** CI jobs run nested in `forgejo-dind`, under one image that is fully allowed.
  UDP sent without `connect()` (QUIC, most DNS clients) is not seen, so cloudflared's QUIC traffic
  may not show. Host processes are not watched. Containers built from a local image ID have no
  repository (Linkwarden's database, sites-router), so the key is the ID and changes on rebuild.
- **Terra's kernel.** Terra runs a mainline 7.2 kernel that Falco 0.45 is not tested against.
  If `egress-watch-falco` fails to load its probe, stop it there; the NixOS hosts run 6.12.
- **CDN address churn.** A pair learned by IP fails in enforce mode when a CDN moves the service.
  Allowlist such services by name or published range, not by the learned addresses.
- **Allowlisted-destination abuse.** An attacker who sends data to an allowed destination (a
  registry, Cloudflare, a cloud API) is not reported. Keep `dest = ["*"]` to the dind image, and
  keep wide CIDRs to the image that needs them.
- **Cost.** Falco is limited to 512 MB and half a core; the watcher to 256 MB and a quarter core.
  If Falco logs dropped events on a busy host, raise `engine.modern_ebpf.buf_size_preset`.

## Disabled Suricata rules

`security-stack/suricata-disable.conf` lists the SIDs that suricata-update comments out. It is
mounted at `/etc/suricata-update/disable.conf`, not in `/etc/suricata`: the image's entrypoint
chowns that directory, and a read-only file there would stop the container. The startup command
and the daily update in `maintain.py` both pass `--disable-conf`. Add a SID there, one per line,
with a comment that says why. It applies on the next `flake-rebuild` (Suricata restarts).

| SID | Rule | Why |
|---|---|---|
| 2200121 | SURICATA Ethertype unknown | About 93% of alerts (2026-12-20: 8,096 of 8,716 on Vincent, 8,174 on Rinoa). Non-IP LAN frames. Every one also went to Gotify. |

### What reaches your phone

The bridge (`gotify_bridge.py`) reads Suricata's `eve.json` and sends a Gotify message only for
alerts of severity 1 (high) or 2 (medium). Severity 3 alerts, which are almost all of the
"ET INFO" and "SURICATA" protocol notes, stay in EveBox and Wazuh and do not notify. The same
signature between the same two hosts is sent at most once per hour. An alert with no severity
always notifies. Replayed over the first day, this turned about 15,000 alerts into 7 messages.

Tune it with `GOTIFY_MAX_SEVERITY` (default 2) and `GOTIFY_COOLDOWN_SECONDS` (default 3600) in
the bridge's environment. Review severity 3 in EveBox now and then; nothing there pages you.

### Suppressed alerts

`security-stack/suricata-threshold.conf` silences a rule for one address while it stays on for
everything else. `prepare.py` copies it to `/etc/suricata/threshold.config` at start and passes
`--set threshold-file`. Add `suppress gen_id 1, sig_id N, track by_src|by_dst, ip A` lines with a
comment that says why. It applies on the next `flake-rebuild`. Suricata cannot match a port.

| SID | Rule | Scope | Why |
|---|---|---|---|
| 2221010 | HTTP unable to match response to request | to Vincent `192.168.1.185` | Loki (3100) and EveBox (5636) shipping: 842 and 725 alerts on Vincent, 988 and 1,793 on Rinoa (2026-12-22). |
| 2221033 | HTTP Request abnormal Content-Encoding | to Vincent | Loki pushes (snappy bodies): 387 on Vincent. |
| 2012888 | Http Client Body contains pwd= in cleartext | to Vincent | Log lines that contain `pwd=`, pushed to Loki. Costs one real check: a cleartext `pwd=` sent to Vincent no longer alerts. |
| 2012888 | Http Client Body contains pwd= in cleartext | to Rinoa | The same log lines, since Loki moved to Rinoa: 85 of the 123 Suricata pages in Gotify from 2026-12-22 to 2026-12-31. Costs the same check for Rinoa. |
| 2019102 | ET DOS Possible SSDP Amplification Scan | from Rinoa `192.168.1.110` | Rinoa's UPnP discovery to the router (`192.168.1.1:1900`): 29 alerts. |
| 2221010 | HTTP unable to match response to request | from Vincent | Vincent's replies to the same shipping: 4,394 in about an hour after the `to Vincent` line went live. |
| 2027757, 2027867 | DNS query for a `.to` or `.life` TLD | from Rinoa | Rinoa's *arr and download containers look up tracker domains: 44 and 22 alerts on 2026-12-22, each paged Gotify at severity 2. Other hosts still alert. |
| 2047122, 2071637, 2035173 | DNS query for argotunnel.com, Tailscale control plane, codeberg.org | from Vincent | Egress watch resolving `allowlist-common.toml` names every 10 minutes: 316 each, in step. Vincent runs neither cloudflared nor Tailscale. Costs a real check: such a lookup from Vincent no longer alerts. |

The plain-HTTP log shipping itself is still unencrypted on the LAN. Keep secrets out of logs.

Other top alerts on 2026-12-21 (last two EVE files, read-only), not suppressed. Review them later:

| SID | Rule | Vincent | Rinoa |
|---|---|---|---|
| 2013504 | ET INFO GNU/Linux APT User-Agent Outbound | 839 | - |
| 2034635 | ET INFO Python BaseHTTP ServerBanner | 658 | 659 |
| 2221010 | SURICATA HTTP unable to match response to request | 341 | 680 |
| 2221036 | SURICATA HTTP Response excessive header repetition | - | 340 |
| 2047122 | ET INFO DNS Query to Cloudflare Tunneling Domain (argotunnel .com) | - | 141 |
| 2016149, 2016150, 2033078 | ET INFO STUN Binding Request/Response | - | 117 each |

## Add network coverage later

No capture NIC or traffic mirror has been configured on Locke or Valefor.
The initial sensors cover their own VMs. They do not cover the whole network.

Proxmox configuration consists of one-time native networking settings, recorded in [the network runbook](network.md#one-time-proxmox-capture-setup).
No Proxmox Nix module, pyinfra service, new VM, or hypervisor security application is needed.
Each existing sensor VM receives an additional isolated virtual NIC for packet copies.
Preserve its management NIC, address, and default route.

After a capture NIC and its isolation are verified, extend that guest's declaration:

```nix
interfaces = [ "ens18" "ens19" ];
captureInterfaces = [ "ens19" ];
```

Use the actual guest interface name. The module disables DHCP, IPv6, and forwarding on declared capture interfaces.
It refuses to isolate an interface that carries a default route.
Proxmox must also prevent capture-NIC egress into production.

Locke needs feeds from `enp5s0`, `enp6s0f0`, `enp6s0f1`, and relevant guest paths.
Valefor needs feeds from `enp1s0` and relevant guest paths.
Physical-port capture alone misses guest traffic that stays inside a virtual bridge.
Promiscuous mode alone does not deliver other clients' packets to a VM.
NIC passthrough would remove an existing port from its bridge; all current wired ports are in use.

Traffic that bypasses both hypervisors needs a router or switch mirror feed.
That includes ordinary client internet traffic and some LAN or Wi-Fi traffic.
Encrypted HTTPS and VPN payloads remain encrypted.

## Operations and storage

Each host manages its selected services through `docker-container-security-stack.service`.
Stopping the unit preserves named volumes. Never use `docker compose down -v` on production.

An hourly timer rotates Suricata logs and expires old Wazuh events. It updates Suricata rules at most once daily.
EveBox targets three days and 4 GB of events by default.
Wazuh removes dated alert/archive indices after three days, or earlier above a 10 GiB budget.
The current day's index is preserved, so this budget is not a hard disk limit.
Suricata logs rotate daily or above 128 MB, with eight rotated files; the timer checks them hourly.
Vincent shares its disk with existing services and runners. Check free space during initial operation.

Back up the private runtime directory and persistent Docker volumes together.
Preserve `credentials.json`, CA private key, certificates, sensor enrollment files, and both agent cursors.
Restoring only the configuration without databases can lose enrolled identities.
Leaf certificates last 825 days. Renewal requires operator maintenance before expiry; startup preserves existing certificates.
The EveBox bootstrap follows its pinned 0.31.0 SQLite schema and needs review before an EveBox upgrade.

The notification bridge retries failed Gotify requests and keeps its cursor on disk.
Agent forwarding positions also persist. Retention can remove old events during an extended outage.
Do not run `docker compose config` in shared logs: it expands runtime credentials.
Use `docker compose config --quiet` for configuration checks.

To roll back activation, select the previous NixOS generation on that guest.
Keep the runtime directory and Docker volumes for recovery.

## Verification evidence

Terra ran isolated central and sensor projects using the package's pinned images.
A controlled ICMP alert reached EveBox, Wazuh's searchable index, and the test Gotify receiver from both sensor identities.
Events written while forwarders were stopped reached both central stores after restart.
A central restart preserved credentials, CA identity, sensor keys, and stored events.
Fresh EveBox initialization accepted the generated password and rejected an incorrect password.
Rule updates, log rotation, enrollment with CA verification, container health, and retention maintenance were exercised.

The Nix runtime package runs ten unit tests during its build.
The full Vincent and Rinoa configurations evaluate successfully.
Production checks on 2026-10-25 found Vincent healthy, EveBox HTTPS responding, and the Wazuh dashboard responding with CA verification.
Rinoa initially failed because enrollment files were missing. After secure installation and restart, all four sensor containers became healthy.
Vincent reports the Rinoa Wazuh agent as active. EveBox records contact from its forwarder. Both maintenance timers are active.
CrowdSec reads Traefik access logs. Barrett retains its NordVPN connection and LAN route, and the qBittorrent proxy returns HTTP 200.
Actual Headscale access and wider capture feeds remain unverified. Cloudflare client attribution is fixed pending deploy; the runbook below is its acceptance check.
