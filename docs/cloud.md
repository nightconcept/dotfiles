# Cloud Windows CI runner

Cloud is the Debian 13 PC, managed through `hosts/linux/cloud/main.py`.
Deploy the complete host from the repository root:

```bash
just cloud
```

The command prompts for sudo, manages Docker Engine from Docker's Debian
repository, builds Forgejo Runner 13.2.0 for Windows from a pinned upstream
commit, and starts a Windows Server 2025 VM using Docker Compose and KVM.
Windows installation continues asynchronously; watch it at
<http://127.0.0.1:8006>. RDP is available on localhost port 3389.
The first automatic login runs provisioning, which then disables automatic login
and removes the image's Windows Update pause settings.
Windows needs an appropriate license for ongoing use.

## Resources and storage

- Four virtual CPUs, 10 GiB RAM, two concurrent jobs. Cloud has 16 GB; the
  host keeps about 4 GB with the desktop off. A RAM change applies when
  `just cloud` recreates the container, which restarts Windows: deploy when no
  job runs.
- A growable 90 GiB qcow2 disk under `/var/lib/cloud-windows-runner`.
- Keep at least 20–30 GiB free on Cloud for Debian, Docker, and image builds.
- Persistent provisioning and credentials live under `/opt/cloud-windows-runner`,
  owned by root with restricted permissions. The administrator password is
  generated once in its `.env`; deployment never prints it.
- The VM container image is pinned by digest. Changing `VERSION` on an existing
  disk does not upgrade or reinstall Windows. Maintain Windows through Windows Update.
- Container recreation and `docker compose down` preserve the guest disk.

## Desktop (off)

Cloud boots to text mode (`HeadlessModule` in `hosts/linux/cloud/main.py`).
KDE, SDDM, NoMachine, CUPS, Bluetooth and ModemManager stay installed but do
not run. Their RAM goes to the Windows VM. Reach cloud over SSH. The Windows
console is still at <http://127.0.0.1:8006> through an SSH tunnel
(`ssh -L 8006:127.0.0.1:8006 cloud`).

To turn the desktop back on, replace `HeadlessModule().deploy()` with
`HeadlessModule().remove()` in `main.py` and run `just cloud`. That sets
`graphical.target`, starts the display manager and re-enables the other
services. Lower `RAM_SIZE` to 8G first, or the host runs short of memory.

## Registration

The runner serves the whole instance. Register it from the administrator page,
<https://forge.solivan.dev/admin/actions/runners>, not from a repository's or a
user's settings: a runner registered there only takes that repository's or
user's jobs, and every other repository's Windows jobs wait forever. Choose
**Create new runner**, name it `cloud-windows`, and copy its UUID and token.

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
managed runner configuration inside the VM. Confirm `cloud-windows` appears online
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

`just cloud` updates the shared provisioning files and uses Docker's build cache.
A new `run.ps1` is copied into the VM by the running launcher and applies the next
time the `ForgejoRunner` task starts (a reboot, or restart the task inside Windows).
Restart the task, when no job is running, to load a rebuilt executable or updated
`config.yml`; a changed `connection.yml` needs no restart. It does not reinstall the OS.
Changes to `bootstrap.ps1` only apply on a fresh Windows install.

Validation after installation: confirm the runner appears online, run a workflow
with `runs-on: windows-latest` that checks out its repository and executes `pwsh`,
then test an artifact upload/download and a real project build. Reboot Cloud and
confirm the runner returns online. Rerun `just cloud` to verify disk and runner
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
