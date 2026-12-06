# Mac mini desktops (auron, yuna)

Auron and Yuna are headless-style Mac minis. They share one setup: auto login,
restart after power failure, and the RustDesk client.

## Auto login

`modules.darwin.systemSettings.autoLoginUser = "danny"` sets the loginwindow
preference. Nix cannot create the stored password (`/etc/kcpassword`).

1. Turn FileVault off. macOS blocks auto login while it is on.
2. Turn on System Settings, Users & Groups, Automatic login. Do this once per Mac.
3. Run `sudo darwin-rebuild switch --flake .#<host>`.

Check with `fdesetup status` and `defaults read /Library/Preferences/com.apple.loginwindow autoLoginUser`.

Trade-off: with FileVault off the disk is not encrypted. Keep these Macs
physically safe.

## RustDesk

Both Macs install the `rustdesk` cask. RustDesk adds its own launch items
(`com.carriez.RustDesk_service` daemon and `RustDesk_server` agent) when you
grant permissions. Do not manage them in Nix.

After a fresh install, grant Screen Recording and Accessibility once, then:

- Settings, Network: ID and relay server `192.168.1.110`, key from Rinoa
  (see [Docker](docker.md)).
- Settings, Security: unlock, turn on Enable direct IP access, set a permanent password.

Connect by IP (direct, port 21118) or by RustDesk ID through Rinoa. Direct IP
is not encrypted; use the LAN or Tailscale only. RustDesk rewrites its config
file at launch, so set options in its UI, not by editing `RustDesk2.toml`.

## Leaving casks out on one host

`modules.darwin.homebrew.excludeCasks` removes casks from the shared and desktop
lists for that host only. Auron skips `alt-tab`, `discord`, `plex`, `vlc`, and
`zotero`. The Homebrew module uses `cleanup = "zap"`, so the next rebuild
uninstalls an excluded cask and deletes its app data. Back up data first.

## Never sleep

`systemSettings.neverSleep = true` sets `power.sleep.computer` and `display` to
`never`. Auron sets it so the runner and RustDesk stay reachable. Without it the
Mac stays awake only while RustDesk holds a sleep assertion.
