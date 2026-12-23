# AGENTS.md (Hub)

Personal dotfiles as a Nix flake supporting NixOS, nix-darwin, and home-manager.
⚠ This file is hard-limited to ≤100 lines. Update spokes, not the hub.

## Documentation Hub (Spokes)

- [Architecture](docs/architecture.md) - Directory structure, hierarchy, and profiles.
- [Bootstrap](docs/bootstrap.md) - How to install and setup new systems.
- [SOPS](docs/sops.md) - Secret management and storage conventions.
- [Docker](docs/docker.md) - Container modules and networking.
- [Network](docs/network.md) - LAN topology, hypervisors, VM/IP map, troubleshooting order.
- [UniFi](docs/unifi.md) - DHCP reservations from `lib/hosts.toml`, `just lan-check`, the unifi-network MCP.
- [Hyprland](docs/hyprland.md) - Desktop environment components and keybindings.
- [Hermes](docs/hermes.md) - Hermes agent on terra: model-safety alerts (Gotify), approval deny rules, Pi-hole blocks.
- [T3 Code](docs/t3code.md) - T3 Code providers from Home Manager, Edea (Hermes) over ACP.
- [Fleet check](docs/fleet-check.md) - Daily deterministic fleet report from terra to Gotify.
- [AI Stack](docs/ai.md) - Terra inference and Hermes module, software pins, deployment, and upgrade flow.
- [Yuffie](docs/yuffie.md) - Nightly flake update builder: update policy, build gate, binary cache, reprovisioning runbook.
- [Terminal](docs/terminal.md) - Installation guide for Ghostty and WezTerm.
- [Forgejo runners](docs/forgejo-runners.md) - CI label contract, runner hosts, health alerts, wedged-dind recovery.
- [Forgejo runner (macOS)](docs/forgejo-runner-darwin.md) - Auron as the macOS runner: labels, token, agent lane, ops.
- [Logging](docs/logging.md) - Loki, Grafana and Alloy: central logs on Vincent, alerts to Gotify, deploy runbook.
- [Backups](docs/backups.md) - Terra's Jeanne and Lancelot mounts, the daily titan-backup mirror and its restic snapshots.
- [Mac mini desktops](docs/darwin-desktops.md) - Auron and Yuna: auto login, power recovery, RustDesk.
- [RustDesk on terra](docs/rustdesk.md) - Pinned .deb install through pyinfra, one-time setup, upgrade.

This repo is the mechanism: machine config and how it works. Intent (where data lives, cross-machine plans, decisions) is in the home repo, `~/git/home` (see its `docs/home-vs-dotfiles.md`). Plans here are only for changes to this repo's code.

## Common Commands

### Rebuild & Deployment Commands
- **Every host: `flake-rebuild <hostname>`.** This is how Danny rebuilds, and what to tell him to run. It is a fish function (`modules/home/programs/shell/fish.nix`) that finds the host's config type and runs locally or over SSH:
  - pyinfra host (`hosts/linux/<host>/main.py`): `pyinfra @local` or `pyinfra <user>@<host>`.
  - NixOS: `sudo nixos-rebuild switch`, or for another host `nixos-rebuild switch --target-host --build-host <host> --use-remote-sudo` (it builds on the target).
  - Darwin (local only): `sudo darwin-rebuild switch`. Home Manager: `home-manager switch --impure`.
- It rebuilds from the current flake lock. It does not run `nix flake update`; update inputs only when asked.
- A switch restarts changed units that are running and starts new ones. It does not start an existing unit that is dead (for example one stopped by a failed dependency): start that with `sudo systemctl start <unit>` after the switch.
- The commands it wraps, for reference or when the fish function is not available: `nixos-rebuild switch --flake .#<hostname>`, `sudo darwin-rebuild switch --flake .#<hostname>`, `home-manager switch --flake '.#<profile_or_hostname>'`, and `just <hostname>` (pyinfra directly).
- Use `just <hostname>` only to deploy the full named host. Never add or use one-off deployment entrypoints.

### Windows (yuki)
Run `yuki` from the `windows/` directory to manage packages.
Desktop (Arke, startup, benches, undo): [docs/windows-desktop.md](docs/windows-desktop.md).

## Engineering Standards

- **Python**: Follow [Google's Python Style Guide](https://google.github.io/styleguide/pyguide.html). Use **Ruff** and **ty**.
- **Conventional Commits**: Use [Conventional Commits](https://www.conventionalcommits.org/) for all PRs and commits.
  - `feat:` for new features
  - `fix:` for bug fixes
  - `docs:` for documentation changes
  - `style:` for formatting, missing semi colons, etc; no code change
  - `refactor:` for refactoring production code
  - `test:` for adding missing tests, refactoring tests; no production code change
  - `chore:` for updating grunt tasks etc; no production code change
- **Credential Protection**: Never log, print, or commit secrets. Protect `.env`, `.git`, and system configs.
- **Contextual Precedence**: `CLAUDE.md` files in subdirectories take absolute precedence for local context.

## Project Overview

Nix flake configuration for personal dotfiles using `nixpkgs-unstable`. Each major directory has a `CLAUDE.md` with area-specific context.
