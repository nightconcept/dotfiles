# Quistis: Windows CI runner

Quistis is the Debian 13 PC, managed through `hosts/linux/quistis/main.py`.
Deploy the complete host from the repository root:

```bash
just quistis
```

The command prompts for sudo, manages Docker Engine from Docker's Debian
repository, builds Forgejo Runner 13.2.0 for Windows from a pinned upstream
commit, and starts a Windows Server 2025 VM using Docker Compose and KVM.
Windows installation continues asynchronously; watch it at
<http://127.0.0.1:8006>. RDP is available on localhost port 3389.
The first automatic login runs provisioning, which then disables automatic login
and removes the image's Windows Update pause settings.
Windows needs an appropriate license for ongoing use.

Quistis was named `cloud` until December 2026. The runner's paths
(`/opt/cloud-windows-runner`, `/var/lib/cloud-windows-runner`), its container
(`cloud-windows-runner`) and the Windows account (`cloud-admin`) keep the old
name: they hold the VM disk and credentials, and renaming them gains nothing.
Cutover steps: [Rename from cloud](#rename-from-cloud).

## Resources and storage

- Four virtual CPUs, 10 GiB RAM, two concurrent jobs. Quistis has 16 GB; the
  host keeps about 4 GB with the desktop off. A RAM change applies when
  `just quistis` recreates the container, which restarts Windows: deploy when no
  job runs.
- A growable 90 GiB qcow2 disk under `/var/lib/cloud-windows-runner`.
- Keep at least 20–30 GiB free on Quistis for Debian, Docker, and image builds.
- Persistent provisioning and credentials live under `/opt/cloud-windows-runner`,
  owned by root with restricted permissions. The administrator password is
  generated once in its `.env`; deployment never prints it.
- The VM container image is pinned by digest. Changing `VERSION` on an existing
  disk does not upgrade or reinstall Windows. Maintain Windows through Windows Update.
- Container recreation and `docker compose down` preserve the guest disk.

### Cleanup inside Windows

`run.ps1` runs these at start and then every hour. It logs what it does in `run.log`:

- Removes job folders in `C:\ForgejoRunner\work` that are more than 12 hours old. No
  job can run that long (`config.yml` stops it at 3 hours), so these are leftovers
  from a killed runner or a locked file.
- With under 25 GiB free and no job folder in use, clears the download and unpack
  caches in `C:\ProgramData\ember-ci`. Installed tools stay.

At start it also adds Defender exclusions for those two folders only. The runner
takes trusted repositories only, so their build output is not scanned in real time.

## Desktop (off)

Quistis boots to text mode (`HeadlessModule` in `hosts/linux/quistis/main.py`).
KDE, SDDM, NoMachine, CUPS, Bluetooth and ModemManager stay installed but do
not run. Their RAM goes to the Windows VM. Reach quistis over SSH. The Windows
console is still at <http://127.0.0.1:8006> through an SSH tunnel
(`ssh -L 8006:127.0.0.1:8006 quistis`).

To turn the desktop back on, replace `HeadlessModule().deploy()` with
`HeadlessModule().remove()` in `main.py` and run `just quistis`. That sets
`graphical.target`, starts the display manager and re-enables the other
services. Lower `RAM_SIZE` to 8G first, or the host runs short of memory.

## Registration

The runner serves the whole instance. Register it from the administrator page,
<https://forge.solivan.dev/admin/actions/runners>, not from a repository's or a
user's settings: a runner registered there only takes that repository's or
user's jobs, and every other repository's Windows jobs wait forever. Choose
**Create new runner**, name it `quistis-windows`, and copy its UUID and token.

After the first deployment creates the provisioning directory, edit:

```bash
sudoedit /opt/cloud-windows-runner/provision/connection.yml
```

Enter the following, substituting the UUID and token displayed by Forgejo:

```yaml
server:
  connections:
    forgejo:
      url: https://forge.solivan.dev
      uuid: YOUR-RUNNER-UUID
      token: YOUR-RUNNER-TOKEN
```

Do not paste tokens into shell commands or commit them. Keep this protected file
for subsequent boots and deployments. The launcher (`run.ps1`) is a supervisor
that never gives up: while the file is empty or incomplete it waits and polls the
share every 30 seconds, and it restarts the runner 15 seconds after it exits.
Credentials take effect within about a minute of saving the file, with no VM or
container restart: the launcher restarts the runner when the file's contents
change (a running job is interrupted). It combines this connection block with the
managed runner configuration inside the VM. Confirm `quistis-windows` appears online
in Forgejo. The launcher's own log is `C:\ForgejoRunner\run.log`; it never
records connection values.

The `ForgejoRunner` scheduled task runs at boot as SYSTEM. Jobs execute inside
the Windows VM with those privileges: use this runner for trusted repositories.
The host provisioning share is read-only to the guest; Docker's socket is not
mounted into Windows. Web console and RDP ports bind only to localhost.

## Workflows and updates

The runner advertises `windows-latest`, `windows-2025`, `self-hosted`, `windows`,
and `x64`, all using the host executor. Git, PowerShell 7, Node.js LTS, and unzip
(which `jdx/mise-action` needs) are installed through Chocolatey from the list in
`run.ps1`; changing that list reinstalls at the next task start. Visual Studio, Windows SDKs, .NET SDKs, and other
project-specific tools must be added when required by a workflow. This is not
the complete GitHub-hosted Windows tool image.

Forgejo officially supports and tests its runner on Linux; this Windows build
needs validation against real workflows. Matching GitHub labels does not promise
full GitHub Actions compatibility, including checkout, cache, and artifacts.
The cache server is initially disabled. Existing Linux runners on Vincent are
unaffected. Labels for every pool: [forgejo-runners.md](forgejo-runners.md).

`just quistis` updates the shared provisioning files and uses Docker's build cache.
A new `run.ps1` is copied into the VM by the running launcher and applies the next
time the `ForgejoRunner` task starts (a reboot, or restart the task inside Windows).
Restart the task, when no job is running, to load a rebuilt executable or updated
`config.yml`; a changed `connection.yml` needs no restart. It does not reinstall the OS.
Changes to `bootstrap.ps1` only apply on a fresh Windows install.

Validation after installation: confirm the runner appears online, run a workflow
with `runs-on: windows-latest` that checks out its repository and executes `pwsh`,
then test an artifact upload/download and a real project build. Reboot Quistis and
confirm the runner returns online. Rerun `just quistis` to verify disk and runner
identity are retained.

Runner daemon logs are written inside Windows to
`C:\ForgejoRunner\runner.err.log` and `C:\ForgejoRunner\runner.out.log`.
Normal informational messages go to stderr. The launcher uses `Start-Process`
with separate log files so Windows PowerShell does not treat those messages as
terminating errors when task output is redirected.

## References

- [Windows VM container and installation hooks](https://github.com/dockur/windows)
- [Forgejo runner source and platform support](https://code.forgejo.org/forgejo/runner)
- [Forgejo runner labels](https://forgejo.org/docs/latest/admin/actions/configuration/)
- [GitHub runner images](https://github.com/actions/runner-images)

## Status (probed 2026-12-21)

Wired Ethernet at `192.168.1.51` (dynamic DHCP lease, not yet reserved). Hostname,
`/etc/hosts` and the SSH host key (identical fingerprint to the old `cloud` entry)
are done; stale `cloud`/`.204` known_hosts entries removed from terra. The
dockurr container is still named `cloud-windows-runner` (compose project under
root-owned `/opt/cloud-windows-runner`). Open: UCG reservation + DNS record (needs
`UNIFI_NETWORK_*` in home's `.env`, absent on terra), Forgejo `quistis-windows`
runner registration, container rename.

## Rename from cloud

The repository already uses the new name. The machine, DNS, Forgejo and rotom
change in this order. Do it when no job runs.

1. On the host: `sudo hostnamectl set-hostname quistis`, then change the
   `127.0.1.1` line in `/etc/hosts` to `quistis.nclabs.net quistis`.
2. Pull dotfiles on the host and run `just quistis`.
3. Reboot. The DHCP lease then carries the new name, and the UCG registers
   `quistis.nclabs.net`. Check it with `ssh quistis hostname`. If the name does not
   resolve, add a local DNS record for `192.168.1.51` and remove the `cloud` one.
4. On each SSH client, accept the new name's host key. First compare its
   fingerprint with the old entry (`ssh-keygen -F cloud -l`). Then remove the old
   entry: `ssh-keygen -R cloud`.
5. In Forgejo, create an instance runner named `quistis-windows` (see
   [Registration](#registration)). Put its UUID and token in `connection.yml`, then
   confirm it is online. Delete the `cloud-windows` runner.
6. In `hosts/nixos/rinoa/default.nix`, change `cloud-windows` to `quistis-windows` in
   `ciHealth.expectedRunners`. Then run `flake-rebuild rinoa`.
7. On terra, rename `[host.cloud]` to `[host.quistis]` in `~/.config/rotom/config.toml`
   (two tables and the `order` list). Update its `ssh` address if it uses the name.
