# dotfiles

NixOS, macOS, and Linux system configurations managed by [Nix](https://nixos.org/). Windows is managed by [yuki](windows/), a personal declarative tool wrapping all Windows package manager frontends (Scoop, winget, etc.).

## Uses

- **Shell**: fish
- **Terminal**: ghostty
- **Editor**: vscode
- **Desktop**: Hyprland (NixOS)
- **Theme**: Tokyo Night
- **Font**: Fira Code Nerd Font


## Configuration Paths
- NixOS Laptop - Hyprland DE
- NixOS Server - Headless Plex Server
- Darwin Laptop - Aerospace DE with common macOS applications
- Darwin Desktop - Regular macOS with common macOS applications
- Linux Desktop - Desktop + CLI Linux Applications
- Linux Server - CLI Linux Applications

## Hosts

### NixOS & Darwin Hosts

| Host | Type | Hardware | Purpose |
|------|------|----------|---------|
| `tidus` | NixOS | Dell Latitude 7420 | Linux Laptop with Hyprland DE |
| `aerith` | NixOS | VM | Plex media server |
| `rinoa` | NixOS | VM | General purpose server |
| `vincent` | NixOS | VM | CI/CD runner host |
| `waver` | Darwin | MacBook Pro M1 | macOS Laptop with Aerospace DE |
| `merlin` | Darwin | Mac Mini M1 | macOS Desktop HTPC |
| `yuna` | Darwin | Mac Mini M1 | macOS Desktop (same settings as merlin) |

### Imperative & Declarative Setups (Non-Nix)

| Host | Type | Hardware | Purpose | Management |
|------|------|----------|---------|------------|
| `terra` | Ubuntu | Desktop PC | AI/ML Workstation | [pyinfra](hosts/linux/terra/) |
| `barrett` | Debian | VM | VPN torrent server | script |
| `kids` | Arch | Desktop PC | Linux desktop | [pyinfra](hosts/linux/kids/) |

## Homes

| Home | Type | Hardware | Purpose |
|------|------|----------|---------|
| `desktop` | Linux | Any | Linux Computer with common desktop and CLI tools |
| `server` | Linux | Any | Linux Server with common CLI tools |

## Quick Start

```bash
wget -qO- https://forge.solivan.dev/nightconcept/dotfiles/raw/branch/main/bootstrap.sh | bash
```

For fresh NixOS server installations, see the [Server Setup Runbook](docs/server-setup-runbook.md) which covers pre-bootstrap steps like enabling SSH and setting up networking.

## Manual Usage

### NixOS
```bash
nixos-rebuild switch --flake .#tidus
nixos-rebuild switch --flake .#aerith
nixos-rebuild switch --flake .#rinoa
nixos-rebuild switch --flake .#vincent
```

### Darwin
```bash
sudo darwin-rebuild switch --flake .#waver
sudo darwin-rebuild switch --flake .#merlin
```

### Home Manager (standalone)
```bash
nix run home-manager/master -- switch --flake .#desktop --impure
nix run home-manager/master -- switch --flake .#server --impure
```

### Windows
On a fresh PC, `winget` is available but PowerShell 7 and the Visual C++ runtime that yuki needs (`vcruntime140.dll`) are not. From Windows PowerShell:
```powershell
winget install --id Microsoft.PowerShell --source winget
winget install --id Microsoft.VCRedist.2015+.x64 --source winget
```
Then open a new `pwsh` window and run the installer. It works standalone, with no checkout needed:
```powershell
irm https://forge.solivan.dev/nightconcept/dotfiles/raw/branch/main/windows/install-windows.ps1 | iex
```
It installs Git (the two winget installs above are repeated harmlessly), clones this repo to `~\git\dotfiles`, installs Scoop and yuki, and runs `yuki` against `windows/yuki.lua`.

### Debian
```bash
sudo bash ./scripts/barrett-setup.sh
```

## devenv Base Environment

This repo is a shared [devenv](https://devenv.sh/) base. Sibling repos at `~/git/*` import it for common tooling (`just`) and a pinned nixpkgs. The import is optional — it silently no-ops if `../dotfiles` doesn't exist.

### Downstream usage

In any sibling repo's `devenv.nix`:
```nix
{ pkgs, lib, ... }:

let dotfilesDevenv = ../dotfiles/devenv.nix; in
{
  imports = lib.optional (builtins.pathExists dotfilesDevenv) dotfilesDevenv;

  # project-specific config below
}
```

No `devenv.yaml` changes required.

## License

[MIT](LICENSE)
