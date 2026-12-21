# Traefik + CrowdSec

CrowdSec provides intrusion prevention for internet-facing services via behavior analysis and IP blocking.

## Architecture

- **CrowdSec Engine**: analyzes logs, detects malicious behavior
- **Traefik Bouncer**: forwardAuth middleware `crowdsec-bouncer@docker` that blocks flagged IPs at the proxy level
- Bouncer middleware defined by labels in `../crowdsec/docker-compose.yml`
- **`tunnel` entryPoint** (`:8443`, not published): the only way Cloudflare Tunnel traffic enters.
  It trusts forwarded headers only from cloudflared's pinned address `172.18.255.200`
  and runs the bouncer on every request. See `docs/security.md` (Cloudflare Tunnel and CrowdSec).

## Public vs LAN-only

- A router is public only if its entryPoints include `tunnel`. Everything else is LAN and
  Tailscale only: a tunnel request for it gets 404.
- The Cloudflare hostname's Host header is the public name (`<name>.solivan.dev`), so a
  public router's rule must match it as well as the `.local` name.
- LAN-only routers use `default-whitelist` / `secured@file` (`ipAllowList`).

## Adding CrowdSec Protection to a Service

For any service exposed to the internet, add `tunnel` to its secure router's
entryPoints and keep the bouncer on the router (it then also covers LAN requests):

```yaml
- "traefik.http.routers.myservice-secure.entrypoints=https,tunnel"
- "traefik.http.routers.myservice-secure.middlewares=crowdsec-bouncer@docker"
```

Then add the Cloudflare public hostname as in `docs/security.md`.

Full label set example:
```yaml
- "traefik.enable=true"
- "traefik.http.routers.myservice.entrypoints=http"
- "traefik.http.routers.myservice.rule=Host(`myservice.local.solivan.dev`)"
- "traefik.http.middlewares.myservice-https-redirect.redirectscheme.scheme=https"
- "traefik.http.routers.myservice.middlewares=myservice-https-redirect"
- "traefik.http.routers.myservice-secure.entrypoints=https,tunnel"
- "traefik.http.routers.myservice-secure.rule=Host(`myservice.local.solivan.dev`) || Host(`myservice.solivan.dev`)"
- "traefik.http.routers.myservice-secure.tls=true"
- "traefik.http.routers.myservice-secure.middlewares=crowdsec-bouncer@docker"
- "traefik.http.routers.myservice-secure.service=myservice"
- "traefik.http.services.myservice.loadbalancer.server.port=80"
- "traefik.docker.network=proxy"
```

Local domain: `myservice.local.solivan.dev` | External: `myservice.solivan.dev`

## Public routers (on `tunnel`)

vaultwarden, jellyfin (`config.yml`), audiobookshelf, forgejo (`forge`), zotero-webdav
(`zotero`), opengist (`gist`), seerr (`requests`), bookorbit (`books`), obsidian-livesync
(`obsidian-db`; `/_utils` is denied on the tunnel), starways-site (`config.yml`), git-pages
(`sites`, public name only with `public = true`) and artifacts (likewise).
Linkwarden has a Cloudflare hostname but is LAN-only here.

## Monitoring

```bash
docker exec crowdsec cscli decisions list
docker exec crowdsec cscli metrics
docker exec crowdsec cscli alerts list
```
