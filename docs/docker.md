# Docker Configuration

Docker services are managed as Nix modules in `/modules/nixos/services/docker/containers/`. Each container has its own module that defines:
- Docker compose configuration
- Environment variables
- Volume mounts
- Network configuration
- Traefik labels for reverse proxy

Available container modules include:
- **Media**: jellyfin, plex
- ***arr Stack**: sonarr, sonarr-anime, radarr, bazarr, sportarr, recyclarr, prowlarr, readarr, flaresolverr
- **Books**: audiobookshelf, readarr-books
- **Home Automation**: homepage, uptime-kuma, gotify
- **Infrastructure**: traefik, portainer, watchtower (Nicholas Fedor fork), cloudflare-tunnel
- **Media requests**: seerr (the supported successor to Overseerr and Jellyseerr)
- **Authentication**: vaultwarden
- **Development**: forgejo, forgejo-runner
- **Gaming**: minecraft, enshrouded, palworld
- **Utilities**: freshrss, nextcloud, open-webui, searxng, wg-easy (not enabled), ddclient (module kept; retired on Rinoa), knot
- **Remote access**: rustdesk

Docker networks:
- `proxy` - Shared network for services behind Traefik reverse proxy

Rinoa runs the maintained `ghcr.io/nicholas-fedor/watchtower` fork daily at
04:00. Updates are opt-in: only running containers with the
`com.centurylinklabs.watchtower.enable=true` label are updated, and superseded
images are removed afterward. Watchtower follows the configured image tag; it
does not promote a pinned tag such as `3.5.2` to a newer release line.
CI containers on Vincent (runners, dind, cache) are not on Watchtower; their
tags are pinned and bumped by hand (see [forgejo-runners.md](forgejo-runners.md)).

## Gotify Notifications (Vincent)

Gotify on Vincent pushes alerts for work that needs a person. It listens on
`http://192.168.1.185:8070`, and Rinoa's Traefik routes
`https://gotify.local.solivan.dev` to it (LAN and VPN clients only).

- **Uptime Kuma** sends monitor down/up and certificate expiry alerts through
  a default `Gotify` notification attached to every monitor.
- **Watchtower** on Vincent sends a report after it updates containers or
  fails to update them.
- **Disk space**: `gotify-disk-alert.timer` checks `/` every hour. It sends
  an alert when usage is at or above 85%, repeats it every 24 hours while the
  disk stays full, and sends one message when usage goes below 85%.

On the first start, the module generates the admin password in
`/var/lib/docker-containers/gotify/admin-password`. `gotify-provision.service`
creates the `uptime-kuma`, `watchtower` and `hermes-alerts` applications. Gotify 3 shows an
application token only once, so the service stores each token in
`/var/lib/docker-containers/gotify/tokens/`. If a token file is missing, the
service rotates that application's token. The `host-alerts` application is
added when `diskAlert.enable` is set.

To receive alerts, log in to the web UI as `admin`, then add a client in the
Gotify Android app (or another Gotify client) with the server URL.

## Logs

The Docker daemons on Vincent, Rinoa and Aerith use the journald log driver,
so container output is in the journal with `CONTAINER_NAME`. Alloy ships it to
Loki on Vincent as `source="docker"` with a `container` label. Terra and
Quistis use json-file; their agents read containers through the Docker API.
Query a container in Grafana with `{container="traefik"}`. See [logging.md](logging.md).

## Security stack and reverse-proxy protection

The shared security package has central and sensor roles.
Vincent runs central EveBox/Wazuh services and a local sensor. Rinoa runs a local sensor that reports to Vincent.
Gotify remains on Vincent. CrowdSec remains on reverse-proxy hosts such as Rinoa.
See [the distributed security architecture](security.md) for package boundaries, capture interfaces, placement findings, and implementation status.

The module is `modules/nixos/services/docker/containers/security-stack/default.nix`.
Both host declarations enable their selected role on the next rebuild.
Vincent and Rinoa are active with healthy central and sensor containers.
The encrypted bridge token remains in `modules/nixos/security/sops/suricata.yaml`.
The package passed isolated central and remote-sensor tests on Terra.
See [enablement and test evidence](security.md#enable-vincent-first).

Run the package checks with the repository's Python environment:

```sh
uv run python -m unittest discover -s modules/nixos/services/docker/containers/security-stack -p 'test_*.py'
```

### CrowdSec on Rinoa

The configured CrowdSec service reads Traefik's existing `traefik_traefik-logs` volume.
Its bouncer key is registered through `BOUNCER_KEY_traefik` and shared with the existing Traefik bouncer.
Only routers with `crowdsec-bouncer@docker` enforce CrowdSec decisions. There is no host firewall bouncer or outbound filtering.
The acquisition whitelist covers the LAN and Tailscale IPv4/IPv6 ranges to preserve trusted client access.
Traefik's LAN access rules also permit the Tailscale IPv4/IPv6 ranges.
This whitelist prevents detection from creating bans. It does not remove existing manual decisions.
Barrett's NordVPN traffic and direct LAN services do not pass through this middleware.

Tunnel traffic enters through Traefik's own `tunnel` entryPoint. It trusts forwarded headers only
from cloudflared's pinned address, and it runs the bouncer on every request. Before this change, every
tunnel request showed the Docker gateway `172.18.0.1`. The fix is in configuration, pending deploy and
the Cloudflare changes. Design, per-hostname Cloudflare settings and runbook:
[Cloudflare Tunnel and CrowdSec](security.md#cloudflare-tunnel-and-crowdsec).
Do not trust forwarded headers from any other source.

Logging: LAPI request lines are off (`config.yaml.local`, `api.server.log_level: warning`), and the
bouncer logs at warn. Bans (403) and alerts are still logged. Traefik's `access.log` rotates daily with
`copytruncate` (14 compressed copies), which CrowdSec's tail follows.

Deploy the full Rinoa host:

```sh
flake-rebuild rinoa
```

Check CrowdSec acquisition and bouncer registration:

```sh
docker exec crowdsec cscli metrics show acquisition
docker exec crowdsec cscli bouncers list
```

Terra checks parsed four synthetic Traefik records.
The test bouncer blocked a banned address and allowed LAN and Tailscale clients.
These checks do not validate every VPN application.

## Forgejo Runner Image Cache

The `forgejo-dind` container keeps its image cache in the named volume
`forgejo-runners_forgejo-dind-data`. Before this volume existed, each
recreation of the container left behind an anonymous `/var/lib/docker` volume
of 2-10 GB. `forgejo-dind-prune.timer` runs every six hours and removes images unused
for 3 days and every unused volume. `forgejo-dind-remove-dead-jobs.timer` runs
hourly and removes job containers that are not running and are over 3 hours old
(the job timeout), with their volumes.

## Finance services on Rinoa

The `finance` module manages Actual Budget and Paisa on Rinoa.
Both containers use the `proxy` network. Neither container publishes a host port.
Traefik permits LAN and Tailscale clients through `secured@file`.

- `https://budget.local.solivan.dev` routes to Actual Budget, container port 5006.
- `https://ledger.local.solivan.dev` routes to Paisa, container port 7500.

The image digests preserve the versions from Terra during migration.
Update these digests separately after a backup.

Persistent paths on Rinoa:

- `/home/danny/docker/actual/data` contains the Actual server and user files.
- `/home/danny/docker/paisa/data` contains the Paisa configuration and database.
- `/home/danny/git/ledger` contains the Ledger checkout.

The module refuses to start without these migrated paths.
The daily Ledger sync and monthly house valuation timers also move to Rinoa.
The sync uses the existing SOPS password and SSH identity.
A full Terra deployment no longer starts either finance stack.

Migration status and commands: [finance migration](finance-migration.md).

## Private Compose credentials

The Docker module creates each runtime `.env` file with mode `0600` before the service writes credentials.
It also repairs existing file permissions when the service starts.
This rule covers enabled container modules on both Rinoa and Vincent.

To repair existing files without a service restart, run:

```sh
ssh -t rinoa 'sudo find /var/lib/docker-containers -xdev -type f -name .env -exec chmod 0600 {} +' && ssh -t vincent 'sudo find /var/lib/docker-containers -xdev -type f -name .env -exec chmod 0600 {} +'
```

This command changes file permissions. It does not rotate credentials.

## Adding a New Service Checklist

After deploying a new container with Traefik labels, you must also add DNS records manually:

**Local domain** (`*.local.solivan.dev`): Add a custom DNS record in Pi-hole.
- Pi-hole admin → **Local DNS → DNS Records**
- Domain: `<subdomain>.local.solivan.dev` → IP: `192.168.1.110` (rinoa)

**Public domain** (`*.solivan.dev`): add the router to Traefik's `tunnel` entryPoint, then add a Cloudflare Tunnel public hostname with service `https://traefik:8443` and origin server name `<subdomain>.local.solivan.dev` ([security](security.md#cloudflare-tunnel-and-crowdsec)). Nothing points at the WAN address: ddclient is retired.

## Linkwarden on Rinoa

The `linkwarden` module runs Linkwarden, PostgreSQL 16, and Meilisearch.
Traefik serves `https://linkwarden.local.solivan.dev` to LAN and Tailscale clients.
No container publishes a host port. Add this Pi-hole DNS record before deployment:
`linkwarden.local.solivan.dev` → `192.168.1.110`.

Deploy with `flake-rebuild rinoa`.
Open the URL and register your account. Registration is enabled for trusted clients.

State lives under `/var/lib/docker-containers/linkwarden/`:
`data/` contains archives, `pgdata/` contains PostgreSQL data, and `meili_data/`
contains the search index. The root-only `.env` contains generated credentials.
Credentials persist across rebuilds. Back up the credentials and data together;
stop `docker-container-linkwarden.service` before a filesystem backup.
Do not delete `.env` while retaining the database.

The application follows upstream's `latest` image tag; it is not opted into Watchtower.
SSO, email, and AI tagging are not configured.

## httpSMS on Rinoa

The `httpsms` module runs a self-hosted httpSMS gateway: API, web UI,
PostgreSQL 17, and Redis. The `events` app uses it to send invite and link texts.
Both images build on Rinoa from the pinned `httpsms` flake input. The first
start builds the web UI and takes several minutes.

- `https://httpsms.local.solivan.dev` routes to the web UI (port 3000).
- `https://httpsms-api.local.solivan.dev` routes to the API (port 8000).
  The gateway phone app uses this URL as its server URL.
- Both routes use `secured@file` (LAN and Tailscale clients only).
- Other containers call the API at `http://httpsms-api:8000` on `proxy`.
  The events app uses the private `events-sms` network instead.
- PostgreSQL data: `/var/lib/docker-containers/httpsms/data/postgres`.
- Secrets: `modules/nixos/security/sops/httpsms.yaml`. The module generated
  `db_password` and `system_api_key`. The Firebase values are `CHANGEME`.

The service refuses to start while a secret is `CHANGEME`. After the API
starts, the service adds the events-queue system user to the database.
There is no SMTP, so httpSMS sends no "phone offline" emails.

### Setup

1. Create a Firebase project. Enable **Authentication → Email/Password**.
   Disable **email enumeration protection** (a firebaseui bug).
2. Add `httpsms.local.solivan.dev` to **Authentication → Settings →
   Authorized domains**.
3. Register a **Web app**. Copy its config into `firebase_web/*` in
   `httpsms.yaml` (`sops modules/nixos/security/sops/httpsms.yaml`).
4. Generate a **service account** private key. Paste the JSON into
   `firebase_credentials` as a YAML block scalar (`firebase_credentials: |`).
5. Register an **Android app** with package `com.httpsms`. Download its
   `google-services.json`.
6. Build the Android app from the same httpSMS commit as the flake input.
   Replace `android/app/google-services.json` with your file first. The stock
   APK uses the hosted Firebase project, so it cannot receive your pushes.
7. Add Pi-hole DNS records for `httpsms` and `httpsms-api` to `192.168.1.110`.
8. Set `httpsms.enable = true` in `hosts/nixos/rinoa/default.nix`. Deploy Rinoa.
9. Sign up in the web UI. Install the app on the gateway phone. On the login
   screen, set the server URL to `https://httpsms-api.local.solivan.dev`. Scan
   the phone API key QR code from the web UI.
10. In the httpSMS app settings, set the message expiration to 600 seconds.

The phone must stay on the home Wi-Fi (or Tailscale) to reach the API.

## events on Rinoa

The `events` module runs the events app (`forge.solivan.dev/nightconcept/events`).
The image builds on Rinoa from the pinned `events` flake input.

- The Cloudflare Tunnel routes `events.solivan.dev` to `http://events:8080`.
  There are no Traefik labels and no host port. The app trusts
  `CF-Connecting-IP` because of that.
- The app is not on `proxy`. Only cloudflared reaches it, on `events-edge`.
  Only `httpsms-api` shares `events-sms` with it (API calls and the webhook).
  The events module adds both networks to those two stacks.
- The container runs as `1000:100` with a read-only root filesystem.
- Data: `/var/lib/docker-containers/events/data` (SQLite and photos).
- Backups: `/mnt/titan/backups/events`, nightly at 03:00, 14 days kept.
- Secrets: `modules/nixos/security/sops/events.yaml`. The module generated
  `admin_password` and `httpsms_webhook_key`. The other values are `CHANGEME`.

### Setup

1. Push the events repository to the forge. Run `nix flake update events`.
2. Create a Cloudflare Turnstile widget for `events.solivan.dev`. Put its keys
   in `turnstile_sitekey` and `turnstile_secret`.
3. In the httpSMS web UI, copy the account API key into `httpsms_api_key`.
   Put the gateway phone number (E.164) in `httpsms_from`.
4. In the httpSMS web UI, add a webhook: URL `http://events:8080/hooks/httpsms`,
   signing key = `httpsms_webhook_key`, events `message.phone.delivered`,
   `message.send.failed`, `message.send.expired`.
5. In the Cloudflare Zero Trust dashboard, add the tunnel public hostname
   `events.solivan.dev` with service `http://events:8080`.
   In the `solivan.dev` zone, add the bot protection:
   - Security → Bots: turn on Bot Fight Mode and Block AI bots.
   - WAF custom rule: hostname `events.solivan.dev` and country not `US` →
     Managed Challenge.
   - WAF rate-limiting rule: hostname `events.solivan.dev` and path starts
     with `/login` or `/i/`, 20 requests per 10 seconds per IP → Block.
6. Set `events.enable = true` in `hosts/nixos/rinoa/default.nix`. Deploy Rinoa.
7. Log in at `https://events.solivan.dev/admin/login` with `admin_password`
   (`sops -d modules/nixos/security/sops/events.yaml`).

### LAN preview (before the phone and Cloudflare)

`events.lanPreview = true` serves `https://events.local.solivan.dev` through
Traefik to LAN and Tailscale clients only. Texts and their personal links go to
`docker logs events` instead of a phone, and bot checks are off. Only
`admin_password` is needed. The tunnel and httpSMS are not involved.

Add the Pi-hole record `events.local.solivan.dev` → `192.168.1.110`. Phone and
name login needs no text, so test contacts can use any numbers. Personal links
are under **Contacts**. All LAN clients share one login rate-limit bucket
(5 phone and name logins per 10 minutes), because Traefik is the client IP the app sees.

To go live, set `lanPreview = false` after steps 1–5 and deploy. Delete test
data first if you want a clean start: stop the stack and remove
`/var/lib/docker-containers/events/data/*`.

To update the app, push to the forge, run `nix flake update events`, and
deploy Rinoa. The image tag is the commit, so a new commit builds a new image.

## git-pages on Rinoa

The `git-pages` module serves static sites for forge repos at
`https://sites.solivan.dev/<user>/<repo>/`. Today it serves the Red Star
decompilation progress page. The plan is in the home repo,
`docs/plans/red-star-site-publishing.md`.

- Path: tunnel or LAN -> Traefik (CrowdSec bouncer) -> `sites-router` (Caddy) ->
  `git-pages`. Caddy turns `/<user>/<rest>` into host `<user>.pages.internal`
  and path `/<rest>`, and restores the `/<user>` prefix on redirects.
  git-pages is on its own `sites` network. Only the router joins `proxy`.
- Authorization is the `[[wildcard]]` section in `config.toml`: a push is
  accepted only for the `pages` branch of
  `https://forge.solivan.dev/nightconcept/<repo>.git`. A new site needs a
  webhook on its repo and nothing else; there is no DNS or tunnel change.
- Deploys also need a shared secret. The router rejects `POST`, `PUT`, `DELETE`
  and `PATCH` without `Authorization: Bearer <token>` (SOPS
  `git-pages.yaml`, key `deploy_token`). Set the same value in each webhook's
  Authorization Header field. Reads are open.
- Images are pinned by digest and Watchtower does not touch them. git-pages is
  0.x: read its release notes before changing the pin.
- Data: `/var/lib/docker-containers/git-pages/data`. It is rebuilt from the
  repos, so it is not backed up.
- The LAN name `sites.local.solivan.dev` is always routed. `public = true`
  adds `sites.solivan.dev`.

### Setup

1. In Pi-hole, add `sites.local.solivan.dev` -> `192.168.1.110`.
2. Deploy Rinoa. The module is enabled in `hosts/nixos/rinoa/default.nix`.
3. Check authorization without moving content. The `Dry-Run` header runs only
   the checks:

   ```bash
   curl -X POST https://sites.local.solivan.dev/nightconcept/<repo>/ \
     -H 'Content-Type: application/json' -H 'X-Forgejo-Event: push' \
     -H 'Dry-Run: yes' \
     --data '{"ref":"refs/heads/pages","repository":{"clone_url":"https://forge.solivan.dev/nightconcept/<repo>.git"}}'
   ```

   Expect `200 dry-run ok`. A wrong branch, repo, user or host returns 401.
4. For each repo: Settings -> Webhooks -> Gitea webhook, URL
   `https://sites.solivan.dev/nightconcept/<repo>/` (the LAN name works for a
   test), content type JSON, push events, branch filter `pages`.
5. To go public: in the Cloudflare Zero Trust dashboard, add the tunnel public
   hostname `sites.solivan.dev` with the same settings as
   `forge.solivan.dev`. In the `solivan.dev` zone, add a WAF rate-limiting rule
   for `PUT`, `POST` and `DELETE` on this hostname. Set `public = true` in
   `hosts/nixos/rinoa/default.nix` and deploy.
6. The router is on Traefik's `tunnel` entryPoint. Use the Cloudflare settings in
   [security](security.md#cloudflare-tunnel-and-crowdsec) (service `https://traefik:8443`,
   origin server name `sites.local.solivan.dev`).

## PriceBuddy on Rinoa

PriceBuddy tracks product prices. Its app, MySQL database, and browser scraper
run on Rinoa. Docker volumes hold the app storage and database. Back up both
volumes and `/var/lib/docker-containers/pricebuddy/app.env` together. The app
file contains its encryption key. Keep the generated `.env` as well; it holds
its database credentials and initial admin password.

Add `pricebuddy.local.solivan.dev` → `192.168.1.110` to Pi-hole local DNS.
After deploying Rinoa, open `https://pricebuddy.local.solivan.dev/` on the LAN.
The initial login is `admin@example.com`. On Rinoa, read the generated password:

```sh
sudo sed -n 's/^ADMIN_PASSWORD=//p' /var/lib/docker-containers/pricebuddy/.env
```

Change the password in PriceBuddy. The stored initial password does not change
when you change it in the app.

In PriceBuddy's Settings → Integrations → SearXng, enable search and set the URL
to `http://searxng:8080/search`. Both containers share the Docker proxy network.
The existing SearXNG service enables JSON responses for this integration. The
web route and PriceBuddy route remain restricted to the LAN.

Upstream PriceBuddy prints environment variables and the initial password on
startup. Its Docker log driver is disabled to avoid storing those credentials.
Application logs in the persistent storage volume remain available for diagnosis.

## Bazarr on Aerith

Bazarr finds subtitles for Sonarr and Radarr and saves them beside the video. Its web
UI is `https://bazarr.local.solivan.dev` or `http://192.168.1.118:6767`. Sonarr Anime is
not connected.

**It downloads only when asked.** Ask with `bazarr-get`, on Aerith:

```bash
ssh aerith bazarr-get find "severance"          # prints "show 12" or "movie 34"
ssh aerith bazarr-get show 12 --season 2 --dry-run  # lists what is missing
ssh aerith bazarr-get show 12 --season 2
ssh aerith bazarr-get movie 34
```

It requests English, skips anything that already has an English track or file, and
stops at 20 episodes a run (`--limit`) to protect the provider's daily quota. It
exits 1 if a subtitle was not found.

How automatic downloads stay off: the unit sets the scheduled searches and upgrades
to never on every start. That is not enough, because Bazarr's hourly Sonarr sync
also searches for new episodes. So new shows and movies get the languages profile
`On demand`, which lists no languages, and nothing counts as missing. **Assigning a
profile with languages to a show turns automatic downloads on for it.**

The unit reads the *arr API keys from their `config.xml` files. The provider login is
not in Git: enter the OpenSubtitles.com username (not the email address) and password
once, under **Settings > Providers**.

## Sportarr on Rinoa

Sportarr is a sports PVR in the *arr style. It runs as `sportarr` on Rinoa:
web UI at `https://sportarr.local.solivan.dev` (LAN and Tailscale only) or
`http://192.168.1.110:1867`. Its config and database live in
`/home/danny/docker/sportarr/config`; the library is `/mnt/titan/Sports`,
mounted at `/sports`.

Downloads go to Barrett, like Sonarr's:

- qBittorrent `192.168.1.112:8112`, category `sportarr` (saves under
  `/mnt/titan/downloads/sportarr`).
- SABnzbd `192.168.1.112:8080`, category `sportarr` (completes under
  `/mnt/titan/downloads/usenet/complete/sportarr`).

The container mounts Titan's downloads at the same `/mnt/titan/downloads` path
Barrett reports, so no remote path mapping is needed. Client credentials and
Sportarr's own login live in its database, not in Git. Add the Pi-hole record
`sportarr.local.solivan.dev` → `192.168.1.110` for the named route.

Indexers: until Prowlarr ships its native Sportarr app type, add Sportarr in
Prowlarr under **Settings > Apps** as a *Sonarr* app with URL
`http://sportarr:1867`, Sportarr's API key, and categories 5000 (TV) and 5060
(TV/Sport).

## artifacts on Rinoa

The `artifacts` module runs Artifact Share (`nightconcept/artifact-share`, our fork of
AlexDobrushskiy/artifact-share) at `https://artifacts.local.solivan.dev/<id>`. Traefik with
the CrowdSec bouncer fronts one Go container over SQLite. The image builds on Rinoa from
the pinned `artifact-share` flake input.

- One owner. Pages are private until made public: non-owners get 404. The owner signs in
  with a one-time link (`docker exec artifacts artifact-share owner link`). Agents publish
  with a publisher key (`... key create`) kept in `~/.config/artifact-share/config.json`.
- Pages run in a sandboxed iframe (no network; scripts and styles from cdnjs, jsDelivr,
  unpkg and Google Fonts) and can keep state through `window.claude.use('db')`.
- Artifacts do not expire. Data: `/var/lib/docker-containers/artifacts/data`
  (`artifacts.sqlite3`). It is not backed up yet.
- Setup: add the Pi-hole record `artifacts.local.solivan.dev` -> `192.168.1.110` (there is
  no wildcard). For the public name, add the Cloudflare tunnel hostname, then set `public = true`
  (the app serves one base URL, so this switches the name instead of adding one).
- Upgrade and operation: see the module readme.


## BookOrbit on Rinoa

The `bookorbit` module runs the official `ghcr.io/bookorbit/bookorbit` image. The image is
set by `APP_IMAGE` in `/home/danny/docker/bookorbit/.env` on Rinoa, not in this repo.

- Apply a `.env` change with `sudo systemctl restart docker-container-bookorbit.service`.
- An upgrade can migrate the database. Before a manual upgrade, dump it:
  `docker exec bookorbit-db pg_dump -U bookorbit -d bookorbit -Fc > <file>.dump`
- Indexer plugins are not managed by Nix. They live in
  `data/app/plugins/indexers/<name>/index.mjs`. Install one from **Settings > System >
  Requests**, then add it as an indexer there.
- Installed: `librivox`, `project-gutenberg`, and `libgen` and `zlibrary` from
  [bookorbit-plugins-extra](https://github.com/orbit-plugins/bookorbit-plugins-extra).
  A plugin runs with BookOrbit's full access, so read it before you install it.

## RustDesk server (Rinoa)

Rinoa runs a self-hosted RustDesk server: `hbbs` (ID server) and `hbbr` (relay).
It is not behind Traefik. Clients connect straight to `192.168.1.110`.

| Port | Use |
|---|---|
| 21115/tcp | NAT type test |
| 21116/tcp+udp | ID and rendezvous server |
| 21117/tcp | Relay |

Data and the server key pair live in `/home/danny/docker/rustdesk/data`.
Back up `id_ed25519`: if it changes, every client needs the new public key.

Client setup (Settings, Network, ID/Relay server):

- ID server: `192.168.1.110`
- Relay server: `192.168.1.110`
- Key: the contents of `id_ed25519.pub`

Show the public key with `ssh rinoa 'docker cp rustdesk-hbbs:/root/id_ed25519.pub - | tar -xO'`
(the data folder is root-only, so `cat` on the host fails). Terra's key is set by `modules/linux/programs/rustdesk.py`.
Remote clients reach Rinoa over Tailscale (subnet route `192.168.1.0/24`).

## Image scanning

Every night each Docker host scans the images of its running containers for
fixable HIGH and CRITICAL CVEs and sends one Gotify message with what is new.
Wazuh does not scan images; Trivy does.

| Piece | Where | Module |
|---|---|---|
| Trivy server: the vulnerability database, updated by itself | Vincent, `192.168.1.185:4954`, LAN only, token required | `modules/nixos/services/image-scan` (`server`) |
| Nightly scan, `image-scan.timer` at 05:30 (+ up to 10 min) | Rinoa, Vincent, Aerith | same module (`scanner`) |
| Nightly scan on Terra | Terra (pyinfra) | `modules/linux/services/image_scan.py` |

05:30 is after Watchtower (04:00) and outside Terra's 23:00-04:00 GPU window.
The scan runs `trivy image --server ... --severity HIGH,CRITICAL --ignore-unfixed`
in client mode against each running image from the local Docker daemon (one
scan per image ID). Only layer metadata goes to Vincent. The script is
`modules/nixos/services/image-scan/image_scan.py`; Terra runs the same file
with a Trivy built from the flake's locked nixpkgs, so client and server match.

### Reading an alert

The Gotify application is `image-scan`; the title names the host. Each line is
one container: the count of new CVEs, the worst one, its package and installed
version, and the version that fixes it.

- **New** means the container did not have that CVE in that package last night.
  Nothing new, no message. The first run after deploy lists everything.
- **`[auto-update pending]`** (priority 2): the container has the Watchtower
  label. Watchtower will probably pull a fixed image, so wait.
- **`[still there after 3 nights of Watchtower]`**: the auto-update did not fix
  it. Upstream has not shipped a fix in that tag; pin, switch tag, or ignore it.
- **`PUBLIC`** (priority 8): a fixable CRITICAL in an internet-facing container
  (cloudflare-tunnel, traefik, vaultwarden, forgejo, jellyfin, audiobookshelf,
  seerr, zotero-webdav, bookorbit, artifacts, git-pages, opengist,
  obsidian-livesync). Update it today.
- **`scan failed`** or **`ignore expired`**: sent once, when it starts.

Details per host: `/var/lib/image-scan/last-report.json` (every finding),
`state.json` (what counts as seen). In Grafana:

```logql
{unit="image-scan.service"} |= "image-scan summary"
{unit="image-scan.service"} |= "image-scan container=" |~ "critical=[1-9]"
```

Run a scan by hand: `sudo systemctl start image-scan.service`, then
`journalctl -u image-scan -n 50`. To rebuild the baseline, delete
`/var/lib/image-scan/state.json`; the next run reports everything again.

### Ignoring a finding

Add an entry to `modules/nixos/services/image-scan/ignore.nix`:

```nix
"CVE-2026-12345" = {
  reason = "Only the admin UI reaches the parser, and it is LAN only.";
  expires = "2027-03-01";
};
```

A reason and an expiry date are required; the build fails without them. Add
`purls` or `paths` to narrow it to one package. Deploy the hosts (Terra too).
After the date, Trivy reports the CVE again and the scan sends `ignore expired`
once. Extend the date only with a new reason.

### Pinned images and Renovate

cloudflared, Traefik, Vaultwarden and Forgejo are internet-facing, so they are
pinned by digest in their `docker-compose.yml` (`name:tag@sha256:...`) and
Watchtower leaves them alone (label `...watchtower.enable=false`). The tag is
for people and Renovate; Docker uses the digest. `forgejo-db` stays on
Watchtower.

Renovate (`renovate.json`) reads only those four image references, in the
compose files and in any `image = "...@sha256:..."` in their `.nix` files.

- Digest and patch updates open a PR and merge on a later run once the
  `Nix Flake Check` on the PR is green.
- Minor and major updates stay open as PRs: read the release notes, merge by hand.
- A merge changes only the repository. Deploy with `flake-rebuild rinoa`.

It runs from `.forgejo/workflows/renovate.yml` on the Vincent runners (label
`linux`), daily at 07:00 UTC and on demand (Actions > Renovate > Run workflow).

Setup, once:

1. Make a Forgejo account for the bot (or use yours) with write access to
   `nightconcept/dotfiles`. Create a token with `repository` and `issue`
   read/write and `user` read scopes.
2. In the repository: Settings > Actions > Secrets, add `RENOVATE_TOKEN`.
   Optional: `RENOVATE_GITHUB_COM_TOKEN` (a read-only GitHub token) for release
   notes in PRs.
3. Run the workflow by hand once and check its PRs.

The Renovate image in the workflow is pinned; bump it by hand.

### Deploy

1. Secrets. In `modules/nixos/security/sops/common.yaml`
   (`sops modules/nixos/security/sops/common.yaml`):

   ```yaml
   services:
       image_scan:
           trivy_token: "<openssl rand -hex 32>"
           gotify_token: "<token of Gotify application image-scan>"
   ```

   The Vincent rebuild creates the Gotify application `image-scan`. Until you
   have its token, put a placeholder in `gotify_token`; after the switch, read
   it with `sudo cat /var/lib/docker-containers/gotify/tokens/image-scan.token`,
   put it in sops, and deploy the other hosts. Vincent reads it locally.
2. `flake-rebuild vincent`. Check `systemctl status trivy-server` and
   `curl -s http://192.168.1.185:4954/healthz` (`ok`). The first start downloads
   the database (about a minute).
3. `flake-rebuild rinoa`, `flake-rebuild aerith`, `flake-rebuild terra`.
   Rinoa recreates the four pinned containers once (same image, new reference).
4. Run one scan by hand on each host (above) and read the first message.
