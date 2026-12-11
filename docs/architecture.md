# Architecture

## Directory Structure

- `/flake.nix` - Main flake configuration defining all system outputs
- `/lib/lib.nix` - Helper functions (`mkNixos`, `mkNixosServer`, `mkDarwin`, `mkHome`)
- `/modules/` - Reusable configuration modules organized by platform
  - `nixos/` - NixOS system modules
  - `darwin/` - macOS system modules
  - `home/` - Home Manager modules
  - `linux/` - Non-Nix Linux modules (pyinfra)
    - `ai/` - Terra inference and agent stack, with software pins in `versions.toml`
- `/home/` - Home Manager user configurations
- `/hosts/` - Host-specific configurations
  - `nixos/` - NixOS hosts
  - `darwin/` - macOS hosts
  - `linux/` - Non-Nix Linux hosts (Ubuntu, etc.)
- `/shared/` - Shared resources (e.g., starship.toml)
- `/iso/` - Custom installer ISO configurations
- `/scripts/` - Bootstrap and utility scripts
- `/windows/` - Windows-specific configurations (powershell, winutils)
- `/wallpaper/` - Wallpaper images for theming
- `/docs/` - Architecture and migration docs

## Configuration Hierarchy

### NixOS Systems
1. `flake.nix` calls `lib.mkNixos` or `lib.mkNixosServer`
2. Imports `./modules/nixos` (base NixOS modules)
3. Imports `./hosts/nixos/<hostname>` (host-specific config if exists)
4. Includes Home Manager with `./home` (uses `default.nix` selector)

### Darwin Systems
1. `flake.nix` calls `lib.mkDarwin`
2. Imports `./modules/darwin` (base Darwin modules)
3. Imports `./hosts/darwin/<hostname>` (host-specific config if exists)
4. Includes Home Manager with `./home` (uses `default.nix` selector)

### Home Manager Standalone
1. `flake.nix` calls `lib.mkHome`
2. Imports `./home` with hostname parameter
3. `default.nix` selects appropriate profiles based on hostname

### Linux Systems (Hybrid Management)
1. **System Layer**: Managed via **pyinfra** for declarative configuration of system-level tasks (e.g., packages, services, builds) on standard Linux distros (e.g., Ubuntu, Debian).
   - Entry point: `hosts/linux/<hostname>/main.py`
   - Deployed using `flake-rebuild <hostname>` (auto-detects local vs remote) or `just <hostname>` directly.
2. **User Layer**: Managed via **Home Manager**, bootstrapped automatically by `HomeManagerModule` inside the pyinfra deploy.
   - On first run, `HomeManagerModule` installs Nix (Determinate Systems), clones the dotfiles to `~/git/dotfiles`, installs `home-manager`, and runs `home-manager switch`.
   - Subsequent runs pull the latest dotfiles and re-apply.
3. Leverages `modules/linux/` for system features and `home/profiles/` for user features.

## Profile System

The home configuration uses a profile-based system where `home/default.nix` selects the appropriate profiles based on hostname:

- **tidus**: `base + nixos-laptop` (Dell Latitude 7420 with Hyprland)
- **aerith**: `base + server` (Plex media server)
- **barrett**: `base + server` (VPN torrent server) — deployed via `desktop` flake profile
- **rinoa**: `base + server` (Docker services)
- **vincent**: `base + server` (CI/CD runner with Docker)
- **yuffie**: `base + server` (nightly flake update builder)
- **waver**: `base + darwin-laptop` (MacBook Pro M1)
- **auron**: `base + darwin-desktop` (Mac Mini M1)
- **yuna**: `base + darwin-desktop` (Mac Mini M1)
- **terra**: `base + desktop` (LLM inference server) — deployed via `desktop` flake profile
- **desktop/laptop/server**: Generic standalone profiles used by pyinfra-managed hosts

Terra's inference and agent modules share one [AI stack module](ai.md).
Hugging Face CLI and Colab remain independent tooling.

## Host Configurations

### Proxmox Hypervisors

Locke and Valefor host the server VMs. This repository has no Nix or pyinfra deployment configuration for either hypervisor.
See [Network](network.md) for direct access, VM placement, bridge topology, and management access rules.

### Active NixOS Hosts
- `tidus` - Dell Latitude 7420 laptop with Hyprland desktop
- `aerith` - Plex media server
- `rinoa` - General purpose server (Docker services)
- `vincent` - CI/CD runner host with Docker and Forgejo runner
- `yuffie` - Nightly flake update builder and binary cache; see [Yuffie](yuffie.md)

### Active Darwin Hosts
- `waver` - MacBook Pro M1
- `auron` - Mac Mini M1 HTPC
- `yuna` - Mac Mini M1 (same settings as auron)

### Active Linux Hosts (Non-Nix, managed via pyinfra)
- `quistis` (formerly `cloud`) - Debian Docker host with a Windows Server 2025 Forgejo runner VM; deploy with `just quistis`; see [Quistis](quistis.md)
- `terra` - Ubuntu-based LLM inference server; home-manager profile: `desktop`; Tailscale client using the hosted coordination service. Rinoa provides the home subnet route after enrollment and route approval
- `barrett` - Debian VPN torrent server with NordVPN; home-manager profile: `server`

Deploy either host with: `flake-rebuild <hostname>` (auto-detects local vs remote)
