# Forgejo runner on macOS (merlin)

Module: `modules/darwin/forgejo-runner`, enabled in `hosts/darwin/merlin`.
It runs two launchd user agents:

- `colima`: a Lima VM (Apple Virtualization framework) that serves Docker. Lighter
  than Docker Desktop.
- `forgejo-runner`: the Forgejo runner (`forgejo-runner daemon`).

## Labels

| Label | Runs | Use for |
|---|---|---|
| `macos`, `macos-arm64`, `darwin`, `arm64` (`:host`) | Directly on macOS | Xcode, Swift, signing, anything that needs macOS |
| `ubuntu-latest` (`:docker://ubuntu:22.04`) | In a Linux container in Colima | Linux jobs. Runs arm64 images, not amd64. |

Set `runs-on: macos-arm64` in a workflow to target the Mac.

## Resources (8 GB Mac mini)

Defaults: Colima 2 CPUs, 4 GiB RAM, 40 GiB disk; runner capacity 1. Change them
with `modules.darwin.forgejoRunner.colima.*` and `.capacity`. Colima can disk-grow
but not shrink. Host jobs share the remaining RAM with macOS.

## First-time setup

1. Deploy: `sudo darwin-rebuild switch --flake .#merlin` (run on merlin).
2. In Forgejo open <https://forge.solivan.dev/user/settings/actions/runners>
   (or the organization's runner page) and copy a registration token.
3. On merlin, write it to the token file. Do not put it in a shell command or the repo:

   ```bash
   mkdir -p ~/.config/forgejo-runner && umask 077
   $EDITOR ~/.config/forgejo-runner/token   # paste the token, save
   chmod 600 ~/.config/forgejo-runner/token
   ```

4. The agent retries every 30 s, registers once (state in
   `~/.local/state/forgejo-runner/.runner`), and appears online in Forgejo.

To re-register (new labels or name): stop the agent, delete `.runner`, put a fresh
token in the token file, start the agent.

## Requirements

- **Auto-login.** User agents run only while danny is logged in. Enable automatic
  login in System Settings for a headless Mac. Colima uses the Virtualization
  framework, which needs that session.
- **Homebrew cleanup.** The Homebrew module uses `cleanup = "zap"`. Anything not in
  the config is removed on rebuild. This module uses Nix packages, not brew.

## Operate

```bash
tail -f ~/Library/Logs/forgejo-runner.log ~/Library/Logs/colima.log
launchctl kickstart -k gui/$(id -u)/org.nixos.forgejo-runner   # restart runner
launchctl kickstart -k gui/$(id -u)/org.nixos.colima           # restart Colima
DOCKER_HOST=unix://$HOME/.colima/default/docker.sock docker ps
```
