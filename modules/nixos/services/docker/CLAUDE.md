# Docker Services

Docker containers are Nix modules in `containers/`. Each defines compose config, env vars, volumes, networks, and Traefik labels.

## Network

- `proxy` — shared network for all services behind the Traefik reverse proxy

## Available Container Modules

| Category | Containers |
|----------|-----------|
| Media | jellyfin, plex, seerr |
| *arr Stack | sonarr, sonarr-anime, radarr, bazarr, sportarr, recyclarr, prowlarr, readarr, flaresolverr |
| Books | audiobookshelf, calibre, calibre-web, readarr-books |
| Home Automation | homepage, uptime-kuma, gotify |
| Infrastructure | traefik, portainer, watchtower (Nicholas Fedor fork), cloudflare-tunnel |
| Authentication | vaultwarden |
| Development | forgejo, forgejo-runner |
| Gaming | minecraft, enshrouded, palworld |
| Utilities | freshrss, nextcloud, open-webui, searxng, wg-easy, ddclient, knot |
| Remote access | rustdesk (self-hosted hbbs and hbbr) |

See `containers/traefik/CLAUDE.md` for reverse proxy and CrowdSec configuration.
