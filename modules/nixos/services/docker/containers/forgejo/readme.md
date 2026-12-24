# Forgejo

Forgejo is a self-hosted lightweight software forge. Easy to install and low maintenance, it just does the job.

## Service Details
- **URL**: https://forge.solivan.dev
- **SSH**: Port 2222
- **Container**: codeberg.org/forgejo/forgejo:17 (floating major tag, Watchtower-managed; major bumps manual)
- **Database**: PostgreSQL 16

## Initial Setup

1. Create environment file:
```bash
cat > .env << EOF
DB_PASSWORD=your_secure_password_here
EOF
```

2. Create configuration directories:
```bash
mkdir -p ~/config/forgejo/data
mkdir -p ~/config/forgejo/db
```

3. Start the service:
```bash
docker compose up -d
```

4. Access Forgejo at https://forge.solivan.dev and complete initial setup

## SSH Configuration

`forge.solivan.dev` is behind Cloudflare, which proxies only HTTP(S), so git over SSH uses
a DNS-only name, `forge-ssh.solivan.dev`, that points at Rinoa's LAN address (reachable on
the LAN and over the tailnet subnet route). Port 2222 is not forwarded from the internet.

```
git clone ssh://git@forge-ssh.solivan.dev:2222/nightconcept/<repo>.git
```

The port is in the URL, so no `~/.ssh/config` alias is needed. Add your public key under
Forgejo Settings, SSH Keys.

## Environment Variables

- `DB_PASSWORD`: PostgreSQL database password

## Volumes

- `~/config/forgejo/data`: Forgejo data and repositories
- `~/config/forgejo/db`: PostgreSQL database files

## Ports

- `2222`: SSH for git operations
- `3000`: Web interface (exposed via Traefik)