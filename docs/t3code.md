# T3 Code

T3 Code installs and updates itself and keeps its state in `~/.t3`. The `t3` command is
its own launcher at `~/.local/bin/t3`, put there by `t3 install`, so `t3 update` keeps it
current. An older npm-installed `t3` stays on its own version and can't read the database
after an update; remove it with `npm uninstall -g --prefix ~/.local t3`, then run `t3 install`.
Dotfiles manages the providers in `~/.t3/userdata/settings.json`, and what happens when memory runs out.
Module: `modules/home/programs/t3code.nix`, enabled for terra in `home/default.nix`.

## How the settings are managed

T3 rewrites `settings.json` as you use it (favorites, folded projects), so Home
Manager does not own the file. On each switch, an activation step deep-merges the
module's `providerInstances` into it with `jq` and leaves every other key alone.
T3 reloads the file while it runs; no restart is needed.

A provider setting changed in T3's own settings screen lasts until the next switch,
which puts back the module's value. To keep a change, make it in the module.

## Out of memory

Agents run in transient user scopes (`t3code-*.scope`). systemd's default is to stop a
whole scope when the kernel OOM-kills one process in it. On terra on 2026-12-24 one
runaway script ended every agent that way. The module sets `DefaultOOMPolicy=continue`
in `~/.config/systemd/user.conf`, so only the killed process dies. It applies to all of
the user's units, which then keep running after an OOM kill. A unit with its own
`OOMPolicy=` is unchanged. Check with `systemctl --user show -p DefaultOOMPolicy`.

## Edea (Hermes)

`hermes.enable` adds Edea as the provider `hermes`: T3's ACP driver (`acpRegistry`)
running the local command `~/.hermes/hermes-agent/.hermes/bin/hermes acp`.
`hermes acp` attaches to the running `hermes-gateway` and doesn't start its own
agent, so T3 threads share Edea's memory, skills, MCP servers and approval rules
with Discord. If the gateway is down, the provider can't start a thread.

Pick the model `nemochonk-nano-iq2r-xl` (`custom:terra:8080:nemochonk-nano-iq2r-xl`).

Run Edea threads in **approval-required** mode, with Hermes's session mode left at
`default`. T3 sets the runtime mode per thread (there is no per-provider default),
and full-access would approve Edea's tool calls without asking. That would bypass
the `approvals.mode: manual` safeguard in [hermes.md](hermes.md#hermes-approvals).

Hermes can't message you first over ACP: the protocol only answers prompts.
Scheduled reports go to Gotify instead ([fleet-check.md](fleet-check.md)), and
Discord stays connected as a backup and for the other allowed user.
