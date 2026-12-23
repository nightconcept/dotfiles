# RustDesk on terra

`modules/linux/programs/rustdesk.py` installs the upstream RustDesk `.deb` on terra
through pyinfra (`just terra`). The Macs use the Homebrew cask instead
([Mac mini desktops](darwin-desktops.md)); the server is on Rinoa ([Docker](docker.md)).

## What the module does

- Installs one pinned release (`VERSION`, `SHA256` in the module). The deploy fails if
  the download does not match the checksum.
- Enables `rustdesk.service`, so terra accepts connections by RustDesk ID.
- Does not set the server, key, or password. RustDesk rewrites its own config, so set
  these in its UI.

## Upgrade

Terra does not update RustDesk by itself. To upgrade, set `VERSION` and `SHA256` from
the release page (`gh api repos/rustdesk/rustdesk/releases/latest`), run
`uv run python -m unittest tests.test_rustdesk`, then `just terra`.

## One-time setup on terra

Do this in the desktop session (terra runs X11; RustDesk's unattended access works
less well on Wayland).

1. Settings, Network: ID and relay server `192.168.1.110`, key from Rinoa
   (`ssh rinoa cat /home/danny/docker/rustdesk/data/id_ed25519.pub`).
2. Settings, Security: unlock, set a permanent password.
3. Leave direct IP access off unless you need it. It is not encrypted; use the LAN or
   Tailscale only.

## Remove

Call `RustDeskModule().remove()`. It purges the package; `~/.config/rustdesk` stays.
