# Just commands for dotfiles-nix

default:
    @just --list

# Evaluate all flake configurations (yuffie builds them nightly)
check:
    NIXPKGS_ALLOW_UNFREE=1 nix flake check --impure --no-build

# Check home-manager configurations only
check-home:
    NIXPKGS_ALLOW_UNFREE=1 nix build .#homeConfigurations.desktop.activationPackage --dry-run --impure
    NIXPKGS_ALLOW_UNFREE=1 nix build .#homeConfigurations.laptop.activationPackage --dry-run --impure
    NIXPKGS_ALLOW_UNFREE=1 nix build .#homeConfigurations.server.activationPackage --dry-run --impure

# Check NixOS configurations only (barrett excluded — now Debian/pyinfra)
check-nixos:
    NIXPKGS_ALLOW_UNFREE=1 nix build .#nixosConfigurations.tidus.config.system.build.toplevel --dry-run --impure
    NIXPKGS_ALLOW_UNFREE=1 nix build .#nixosConfigurations.aerith.config.system.build.toplevel --dry-run --impure

# Check Darwin configurations only (may fail due to stylix issues)
check-darwin:
    NIXPKGS_ALLOW_UNFREE=1 nix build .#darwinConfigurations.waver.system --dry-run --impure
    NIXPKGS_ALLOW_UNFREE=1 nix build .#darwinConfigurations.auron.system --dry-run --impure

# Report repos whose mise/devenv toolchains fall behind shared/dev-builds.toml (default: ~/git)
check-repo-deps *paths:
    python3 scripts/check-repo-deps.py {{paths}}

# Update flake inputs
update:
    nix flake update

# Build a specific NixOS configuration without switching
build-nixos config:
    nixos-rebuild build --flake .#{{config}}

# Build a specific Darwin configuration without switching
build-darwin config:
    darwin-rebuild build --flake .#{{config}}

# Build a specific Home Manager configuration without switching
build-home config:
    home-manager build --flake .#{{config}}

# Switch to a NixOS configuration
switch-nixos config:
    sudo nixos-rebuild switch --flake .#{{config}}

# Switch to a Darwin configuration
switch-darwin config:
    sudo darwin-rebuild switch --flake .#{{config}}

# Switch to a Home Manager configuration
switch-home config:
    home-manager switch --flake .#{{config}}

# Clean up build artifacts
clean:
    sudo nix-collect-garbage -d

# Deploy Terra host (Ubuntu) using pyinfra
terra:
    uv run --with pyinfra --with requests pyinfra -y @local hosts/linux/terra/main.py

# Deploy Barrett host (Debian VPN torrent server) using pyinfra
barrett:
    uv run --with pyinfra --with requests pyinfra -y @local hosts/linux/barrett/main.py

# Deploy Quistis host (Debian Docker + Windows Forgejo runner; formerly cloud)
quistis:
    uv run --with pyinfra --with requests pyinfra -y --sudo --use-sudo-password @local hosts/linux/quistis/main.py

# Deploy Kids host (Arch desktop) using pyinfra
kids:
    uv run --with pyinfra --with requests pyinfra -y --use-sudo-password @local hosts/linux/kids/main.py

# Validate Barrett modules without sudo (syntax, rendered configs, correctness checks)
barrett-check:
    python3 scripts/barrett-validate.py

# LAN hosts (lib/hosts.toml) against the UCG's DHCP reservations; see docs/unifi.md.
# Credentials: UNIFI_NETWORK_* from home's .env, the file the unifi-network MCP reads.
unifi_env := env_var_or_default("UNIFI_ENV_FILE", home_directory() / "git/home/.env")

# Report drift between hosts.toml and the UCG (read-only)
lan-check:
    UNIFI_ENV_FILE={{unifi_env}} python3 scripts/lan-hosts.py check

# Create or fix UCG reservations to match hosts.toml (asks first)
lan-apply:
    UNIFI_ENV_FILE={{unifi_env}} python3 scripts/lan-hosts.py apply

# List every client the UCG knows, with reservation and live IP
lan-dump:
    UNIFI_ENV_FILE={{unifi_env}} python3 scripts/lan-hosts.py dump

# Format all Nix files
fmt:
    find . -name "*.nix" -type f | xargs nix fmt

# Format and lint Python files
py-fmt:
    uv run ruff format .
    uv run ruff check --fix .

# Type check Python files
py-check:
    uv run ty check .

# Edit SOPS secrets
edit-sops:
    SOPS_AGE_KEY_FILE=~/.config/sops/age/keys.txt sops modules/nixos/security/sops/common.yaml

