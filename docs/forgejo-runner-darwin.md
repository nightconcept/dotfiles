# Forgejo runner on macOS (auron)

Module: `modules/darwin/forgejo-runner`, enabled in `hosts/darwin/auron`.
Auron is the macOS pool of the label contract in [forgejo-runners.md](forgejo-runners.md).
The module runs launchd user agents:

- `forgejo-runner`: the Forgejo runner (`forgejo-runner daemon`).
- `colima` (off on auron): a Lima VM that serves Docker for Linux container jobs.

## Labels

| Label | Runs | Use for |
|---|---|---|
| `macos-latest`, `macos-arm64` (also `macos`, `darwin`, `arm64`) | Directly on macOS (`:host`) | Xcode, Swift, Metal, signing, darwin Nix builds |
| `ubuntu-latest-arm64` | In Colima, only when `colima.enable = true` | arm64 Linux jobs. Not on auron. |

Set `runs-on: macos-latest` (or `macos-arm64`) in a Forgejo workflow to target the
Mac. Versioned labels such as `macos-15` match no runner.

Labels are written into the runner's config, which the daemon declares to
Forgejo on each start. A label change needs a rebuild and a runner restart, not
a new registration.

## Resources (8 GB Mac mini)

Auron runs host jobs only, capacity 1, with Colima off. Xcode and Metal builds
need the RAM, and vincent already serves Linux jobs. For another Mac, Colima's
defaults are 2 CPUs, 4 GiB RAM and 40 GiB disk (`modules.darwin.forgejoRunner.colima.*`).
Colima's disk can grow but not shrink.

## Agent work on auron

Auron also takes Mac-only agent work (an Xcode or Metal fix loop), one lane at a
time. Host jobs run as `danny`, in the same account and RAM as agent sessions, so
a CI job and an agent build must not run together. Before a long agent session,
stop the runner; start it again after:

```bash
launchctl bootout gui/$(id -u)/org.nixos.forgejo-runner      # pause CI on auron
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/org.nixos.forgejo-runner.plist
```

Jobs for `macos-latest` wait in the queue while the runner is stopped. The queue
monitor alerts after 15 minutes.

## First-time setup

1. Deploy: `sudo darwin-rebuild switch --flake .#auron` (run on auron).
2. In Forgejo open the **instance** runner page,
   <https://forge.solivan.dev/admin/actions/runners>, choose **Create new runner**
   and copy the registration token. A token from a user's or repository's
   settings registers a runner that takes only that owner's jobs.
3. On auron, write it to the token file. Do not put it in a shell command or the repo:

   ```bash
   mkdir -p ~/.config/forgejo-runner && umask 077
   $EDITOR ~/.config/forgejo-runner/token   # paste the token, save
   chmod 600 ~/.config/forgejo-runner/token
   ```

4. The agent retries every 30 s, registers once (state in
   `~/.local/state/forgejo-runner/.runner`), and appears online in Forgejo.
5. Add `"auron"` to `ciHealth.expectedRunners` in `hosts/nixos/rinoa/default.nix`
   and rebuild rinoa, so an offline Mac raises an alert.

To re-register (new name): stop the agent, delete `.runner`, put a fresh token in
the token file, start the agent.

## Requirements

- **Auto-login.** User agents run only while danny is logged in. Auron logs in
  automatically (see [darwin-desktops.md](darwin-desktops.md)).
- **Homebrew cleanup.** The Homebrew module uses `cleanup = "zap"`. Anything not in
  the config is removed on rebuild. This module uses Nix packages, not brew.
- **SSH.** Reach auron at `auron.local` (192.168.1.76, mDNS). Accept its host key
  once by hand on each client after you verify it on the Mac.

## Operate

```bash
tail -f ~/Library/Logs/forgejo-runner.log
launchctl kickstart -k gui/$(id -u)/org.nixos.forgejo-runner   # restart runner
```
