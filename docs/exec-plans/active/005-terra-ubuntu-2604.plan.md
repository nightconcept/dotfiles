# Execution Plan: Terra on Ubuntu 26.04

Status: proposed; nothing run yet
Last reviewed: 2026-12-28
Owner: danny

## Goal

Move terra from Ubuntu 24.04.5 to 26.04.1 LTS without losing remote desktop or LLM serving.

## Approach

Make the two risky changes on 24.04 first, where each one can be tested and undone on its own.
Then run the release upgrade with a full disk image to fall back on.

## What changes on 26.04

| Area | Effect on terra | Handled in |
|---|---|---|
| GNOME has no X11 session | RustDesk relies on an X11 autologin session behind a dummy plug | Phase 1 |
| No ROCm 7.2.3 build | Remove it; ROCm 10.2 comes from a new AMD repo | Phase 2, 5 |
| Python 3.12 to 3.14 | Venvs on `/usr/bin/python` stop working | Phase 5 |
| Third-party apt repos | The upgrader disables them | Phase 5 |
| `sudo-rs`, Rust coreutils | pyinfra and shell scripts may behave differently | Phase 6 |

LLM serving should carry over: Radiance brings its own ROCm in Docker and Strata has its own in
`/opt/therock-7.14.1`. Both need only the kernel's amdgpu driver. No DKMS module is installed.
Terra's kernel is mainline 7.2.2; AMD tests 26.04 with 7.0.

## Phase 0: before anything

- [ ] BIOS update and settings are done, and terra has run a few days without trouble.
- [ ] `flake-rebuild terra` has run, so Radiance NemoChonk is what serves today.
- [ ] Note a baseline: one chat request's speed, `rotom gpu status`, `docker ps`.

## Phase 1: remote desktop, on 24.04

Recommended: an Xfce X11 session. It keeps RustDesk, the dummy plug and autologin as they are.
The other choice is GNOME on Wayland with RustDesk's preview build for unattended access, which
upstream still asks people to test.

- [ ] `sudo apt install xfce4` and keep `gdm3` as the display manager if it asks.
- [ ] Set danny's session to `xfce` in `/var/lib/AccountsService/users/danny`, then reboot.
- [ ] From another machine: connect with RustDesk after the reboot, and after a logout.
- [ ] NoMachine is being removed (2026-12-28), so RustDesk and SSH are the ways in.

Undo: set the session back to `ubuntu-xorg`.

## Phase 2: remove ROCm 7.2.3, on 24.04

- [ ] `apt list --installed 2>/dev/null | grep -i -E 'rocm|amdgpu|^hip|^hsa'` and save the list.
- [ ] `sudo amdgpu-uninstall`, then remove `amdgpu-install` and the three AMD apt source files.
      Do not purge by the pattern `amdgpu*`: it also matches the desktop's graphics libraries.
- [ ] Reboot. Check chat, Hermes and `rotom gpu status`.

Undo: `scripts/setup-rocm-ubuntu.sh`.

## Phase 3: backup

- [ ] Boot a live USB and image `nvme0n1` to `/mnt/lancelot` (5.7 TB free; the disk holds 293 GB).
      `/mnt/storage` and the arrays are separate disks and are not touched.
- [ ] Check the image can be read back before going on.

## Phase 4: upgrade

At the machine, with a monitor and keyboard. Allow an evening.

- [ ] `sudo apt update && sudo apt full-upgrade`, then reboot.
- [ ] Stop `llama-swap` and `hermes-gateway`.
- [ ] `sudo do-release-upgrade`. Keep local versions of changed config files unless the diff
      shows a reason not to, above all `/etc/gdm3/custom.conf`.
- [ ] Reboot. Check the kernel, the network, and that `/mnt/storage`, `/mnt/jeanne` and
      `/mnt/lancelot` are mounted.

## Phase 5: restore

- [ ] `uv sync` in `~/git/dotfiles` first: pyinfra runs from that venv.
- [ ] Re-enable the Docker, Tailscale, Grafana, Falco, Ghostty and mainline apt sources.
- [ ] `flake-rebuild terra`.
- [ ] Rebuild the venvs in `nurse-scraper-bot` and `the-red-star-decomp`.
- [ ] `uv tool upgrade --all --reinstall` (`huggingface-hub`, `google-colab-cli`).
- [ ] Optional, only for host tools such as `rocminfo`: add AMD's
      [26.04 repo](https://rocm.docs.amd.com/en/latest/install/rocm.html) and install
      `amdrocm10.2-gfx1201`.

## Phase 6: verify

- [ ] RustDesk from another machine after a cold boot.
- [ ] A chat request to llama-swap, a Hermes reply in Discord, `rotom gpu status`.
- [ ] `docker ps` matches the baseline.
- [ ] A second `flake-rebuild terra` finishes cleanly. If `sudo-rs` breaks pyinfra, switch with
      `sudo update-alternatives --set sudo /usr/bin/sudo.ws`.
- [ ] Alloy logs reach Vincent; `egress-watch-falco` loads ([security](../../security.md)).
- [ ] libvirt starts; `just lan-check` is clean.

## Rollback

Restore the Phase 3 image from the live USB. A release upgrade cannot be undone in place.

## Follow-up in this repo

- `scripts/setup-rocm-ubuntu.sh` allows 24.04 only and uses AMD's old repo. Rewrite it for the
  new repo, or delete it if terra no longer needs host ROCm.
- `modules/home/programs/shell/fish.nix` and the llama-swap unit set `/opt/rocm` paths.
