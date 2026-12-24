# Forgejo runners

The Forgejo Actions runners for <https://forge.solivan.dev>: which host serves
which label, how they are deployed, how they are watched, and how to recover
them. Why the fleet looks like this (agent testing policy, Mac roles) is in the
home repo: `~/git/home/docs/ci.md`.

## Label contract

A job runs only if a runner advertises every label in its `runs-on`. A label that
no runner has makes the job wait forever. Use only these labels:

| Pool | Host | Labels to use in `runs-on` | Slots |
|---|---|---|---|
| Linux amd64 | vincent | `ubuntu-latest`, `ubuntu-24.04`, `ubuntu-22.04`, `linux`, `docker` | 6 (3 replicas x 2) |
| Windows x64 | quistis | `windows-latest`, `windows-2025` | 2 |
| macOS arm64 | auron | `macos-latest`, `macos-arm64` | 1 |

- `ubuntu-latest` and `ubuntu-22.04` are `catthehacker/ubuntu:act-22.04`.
  `ubuntu-24.04` is `act-24.04`. `linux` and `docker` use the runner's default image.
- `macos-latest` on auron is whatever macOS auron runs, on arm64 (M1). It is not a
  GitHub-hosted image: Xcode and tools are what is installed on auron.
- Do not use `macos-15`, `macos-26` or other versioned macOS labels on Forgejo, or
  host names (`terra`) as labels. Those jobs never start. GitHub-hosted workflows
  in mirrors may keep their GitHub labels.
- auron has no Linux pool. With Colima enabled it would add `ubuntu-latest-arm64`,
  never `ubuntu-latest`, so amd64 jobs do not land on an arm64 VM.

## Hosts

- **vincent** (NixOS VM on locke): `modules/nixos/services/docker/containers/forgejo-runner`.
  Three runner containers share one docker-in-docker (`forgejo-dind`) and one
  cache server. Labels and capacity are written into `config.yml`; the daemon
  declares them to Forgejo at each start, so a label change needs only a
  rebuild, not a new registration.
- **quistis** (formerly cloud; Debian, Windows VM in Docker): [quistis.md](quistis.md).
- **auron** (Mac mini M1, 8 GB): [forgejo-runner-darwin.md](forgejo-runner-darwin.md).
  Host jobs only, capacity 1.

Register every runner at instance scope (<https://forge.solivan.dev/admin/actions/runners>).
A runner registered in a user's or repository's settings takes only that
owner's jobs.

## Images

The runner (`code.forgejo.org/forgejo/runner:13.3.0`) and dind
(`docker:29.10.1-dind`) images are pinned in the module and are not on
Watchtower. On 2026-12-10 Watchtower tried to replace a wedged dind under the
runners. Bump the tags in the module by hand, then rebuild vincent when no job runs.

## Disk

CI's images, job containers and job volumes live on a disk of their own, `/srv/ci` (60 GiB, Proxmox
`scsi1`), so CI cannot fill the root disk. The shared Actions cache (about 10 GiB) stays on the root disk.
If the disk is missing, vincent boots and only the runners stay down.
`forgejo-dind-prune` runs every six hours: images unused for three days, and volumes no job uses.
`forgejo-dind-low-space` checks every ten minutes and prunes at once below 30 GiB free (all but the last two hours).
Run it by hand with `ssh -t vincent sudo systemctl start forgejo-dind-prune`. Four parts of Ember's
Linux suite at once take over 20 GiB, and each stops if less than 25 GB is free.

## Health and alerts

Two Uptime Kuma monitors on vincent alert through Gotify:

- **Vincent container readiness** (`http://192.168.1.185:3002/health`): every
  expected container exists, runs and is healthy.
- **Forgejo CI runners and queue** (`http://192.168.1.110:3003/health`): served
  by `forgejo-ci-health` on rinoa (`modules/nixos/services/docker/containers/forgejo/ci-health.nix`).
  It reads Forgejo's database and answers 503 when an expected runner has not
  polled for 10 minutes or a runnable job has waited 15 minutes. The body names
  the runner or the `runs-on` that is starved. Expected runners are set in
  `hosts/nixos/rinoa/default.nix`.

Read the check by hand: `curl http://192.168.1.110:3003/health`.

## Recover a wedged docker-in-docker on vincent

Signs: `forgejo-dind` shows `(unhealthy)`; `docker exec` into it fails with
`failed to open /proc/<pid>/ns/...`; `docker-container-forgejo-runners.service`
fails again and again with `tried to kill container, but did not receive an exit event`.
The dind process is gone, but dockerd still lists the container. Docker cannot
stop or remove it; only a daemon restart clears it.

```sh
ssh -t vincent sudo systemctl restart docker      # also restarts the security stack
ssh -t vincent sudo systemctl start docker-container-forgejo-runners.service
curl http://192.168.1.110:3003/health             # runners online, queue draining
```

If the restart hangs, reboot vincent. Waiting jobs start on their own when the
runners come back.

## Usage baseline (28 days to 2026-12-10)

Linux: 2,091 jobs, 47 busy hours, about 2 % of capacity; queue wait p90 1.6 min.
Windows: 816 jobs, 33 busy hours, about 2.4 %; wait p90 0.1 min. Load comes in
bursts of agent pushes. Outages and unmatched labels starved jobs, not capacity.
Query recipe: `action_run_job` in the `forgejo` database on rinoa
(`docker exec forgejo-db psql -U forgejo -d forgejo`); status 5 is waiting,
7 is blocked; `started = 0` means the job never ran.
