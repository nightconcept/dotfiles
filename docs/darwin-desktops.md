# Mac mini desktops (merlin, yuna)

Merlin and Yuna are headless-style Mac minis. They share one setup: auto login,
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
