# RustDesk on terra

`modules/linux/programs/rustdesk.py` installs the upstream RustDesk `.deb` on terra
through pyinfra (`just terra`). The Macs use the Homebrew cask instead
([Mac mini desktops](darwin-desktops.md)); the server is on Rinoa ([Docker](docker.md)).

## What the module does

- Installs one pinned release (`VERSION`, `SHA256` in the module). The deploy fails if
  the download does not match the checksum.
- Enables `rustdesk.service`, so terra accepts connections by RustDesk ID.
- Points RustDesk at our server on Rinoa (`custom-rendezvous-server`, `relay-server`,
  `key`) with `rustdesk --option`. It only sets an option that differs, so repeat
  deploys change nothing. RustDesk rewrites its own config file, so the module never
  edits it.
- Does not set the permanent password. That secret stays out of the repo.

## Upgrade

Terra does not update RustDesk by itself. To upgrade, set `VERSION` and `SHA256` from
the release page (`gh api repos/rustdesk/rustdesk/releases/latest`), run
`uv run python -m unittest tests.test_rustdesk`, then `just terra`.

## One-time setup on terra

After the first `just terra`, set the permanent password over SSH, with no desktop.
Type the password at the prompt so it stays out of your shell history:

```sh
read -rs pw && sudo rustdesk --password "$pw"; unset pw
rustdesk --get-id
```

Connect from another machine by that ID. Terra runs X11 behind a dummy plug, so the
login session already exists. Leave direct IP access off unless you need it. It is not
encrypted; use the LAN or Tailscale only. If the options ever look wrong, check them with
`sudo rustdesk --option key`.

## Remove

Call `RustDeskModule().remove()`. It purges the package; `~/.config/rustdesk` stays.
