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
- Sets the permanent password from SOPS key `services/rustdesk/password` in
  `modules/nixos/security/sops/common.yaml`, only when it changes (a hash is kept in
  `/etc/rustdesk/password.sha256`). If the key is missing, the deploy warns and RustDesk
  keeps its current password. `rustdesk --password` takes no other input, so the password
  is on its command line for a moment; that is acceptable on a one-user machine.

## Upgrade

Terra does not update RustDesk by itself. To upgrade, set `VERSION` and `SHA256` from
the release page (`gh api repos/rustdesk/rustdesk/releases/latest`), run
`uv run python -m unittest tests.test_rustdesk`, then `just terra`.

## One-time setup on terra

Add the password to SOPS from a machine that can decrypt (not waver), then deploy:

```sh
sops modules/nixos/security/sops/common.yaml   # add under services: rustdesk: password: <value>
just terra
rustdesk --get-id
```

Connect from another machine by that ID. Terra runs X11 behind a dummy plug, so the
login session already exists. To change the password, edit the SOPS value and deploy
again. Leave direct IP access off unless you need it. It is not encrypted; use the LAN or
Tailscale only. If the options ever look wrong, check them with `sudo rustdesk --option key`.

## Remove

Call `RustDeskModule().remove()`. It purges the package; `~/.config/rustdesk` stays.
