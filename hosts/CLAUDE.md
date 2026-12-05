# Host Configurations

Host-specific configs live in `hosts/nixos/<hostname>/` and `hosts/darwin/<hostname>/`. Hosts are wired into `flake.nix` via `lib.mkNixos`, `lib.mkNixosServer`, or `lib.mkDarwin`.

## NixOS Hosts

| Hostname | Description |
|----------|-------------|
| `tidus` | Dell Latitude 7420 laptop, Hyprland desktop |
| `aerith` | Plex media server |
| `barrett` | VPN torrent server (NordVPN) |
| `rinoa` | General purpose server (Docker services) |
| `vincent` | CI/CD runner (Docker + Forgejo runner), DGM package server (nginx, Titan Games read-only) |
| `yuffie` | Nightly flake update builder and binary cache ([docs](../docs/yuffie.md)) |

## Darwin Hosts

| Hostname | Description |
|----------|-------------|
| `waver` | MacBook Pro M1 |
| `merlin` | Mac Mini M1 HTPC, Forgejo CI runner ([docs](../docs/forgejo-runner-darwin.md)) |
| `yuna` | Mac Mini M1 (same settings as merlin) |
