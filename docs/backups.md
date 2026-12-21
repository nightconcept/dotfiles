# Backups and terra's storage arrays

This page covers the code. Where data is meant to live, and why, is in the home repo:
`~/git/home/docs/storage.md`. The plan and its history are in
`~/git/home/docs/plans/titan-backup-and-layout.md`.

## Terra's arrays

`modules/linux/programs/storage.py` mounts both RAID5 arrays on terra through fstab, by
UUID:

| Mount | Array | Role (set in home) |
|---|---|---|
| `/mnt/jeanne` | md0, 15 TB | Backup of Titan's essential folders, and its restic repository |
| `/mnt/lancelot` | md1, 7.3 TB | Cold storage for Vesper data, AI data, and archived caches |

## titan-backup

Module: `modules/linux/programs/titan_backup/` (`TitanBackupModule`), deployed by
`hosts/linux/terra/main.py`.

Two layers. An rsync mirror in `/mnt/jeanne/titan-backup` (below), then restic
snapshots of that mirror in `/mnt/jeanne/restic/titan`, which give real history.

What it installs:

- `restic` and `jq` from apt.
- `/usr/local/bin/titan-backup` (`titan-backup.sh`): the rsync mirror.
- `/usr/local/bin/titan-backup-restic` (`titan-backup-restic.sh`): the restic steps,
  `backup`, `forget`, `check`, `restore-test` and `stale-check`.
- Services, each a oneshot run as `danny` at idle I/O priority, each needing
  `/mnt/jeanne` mounted, each with `OnFailure=titan-backup-alert@%N.service`:

  | Unit | Timer | Does |
  |---|---|---|
  | `titan-backup.service` | pulled in by the snapshot | rsync mirror from mog |
  | `titan-backup-snapshot.service` | `titan-backup.timer`, daily 05:15 | starts the mirror, waits for it, then `restic backup` of the mirror |
  | `titan-backup-prune.service` | Sundays 07:00 | `restic forget --keep-daily 30 --keep-weekly 13 --prune`, then `restic check --read-data-subset=5%` |
  | `titan-backup-restore-test.service` | the 1st of each month, 08:00 | restores 20 random files from the latest snapshot to a temporary folder on Jeanne, compares their sha256 with the mirror (files changed since the snapshot are skipped), then deletes the folder |
  | `titan-backup-stale.service` | daily 12:00 | fails if the newest snapshot is 36 h old or older |

  All timers are `Persistent=true`. 05:15 is after mog's SnapRAID sync (02:30 to
  02:55) and outside rotom's 23:00 to 04:00 GPU window.
- `titan-backup-alert@.service`: posts `<unit> failed on terra` to Gotify. It needs a
  token in `/etc/titan-backup/gotify.token` (root only) and exits quietly without one.
  It replaces the old `titan-backup-alert.service`, which the deploy removes.

The snapshot `Wants` the mirror rather than `Requires` it: a folder that failed to
mirror still alerts through `titan-backup.service`, and the other folders are still
snapshotted. Snapshots skip `titan-backup/.deleted`. Every restic step waits up to 2 h
for another step's lock instead of failing.

What the mirror script does:

1. Stops if `/mnt/jeanne` is not mounted, so it never fills the root disk.
2. Checks over SSH that mog's pool (`/srv/mergerfs/pool0`) is mounted and
   `/export/titan/Backups` exists. An empty source with `--delete` would wipe the backup.
3. For each folder (`Backups Personal Photos Books Music Audiobooks Comics Software
   data vesper Podcasts Sports aurral`), runs `rsync -aH --delete` from
   `mog:/export/titan/<folder>/` to `/mnt/jeanne/titan-backup/<folder>/`. It reads
   Titan on mog's local disk, never over SMB. `Photos/immich/` (Immich's own library,
   about 19 GB) is excluded.
4. Moves changed and deleted files to `/mnt/jeanne/titan-backup/.deleted/<date>/`, and
   removes dated folders there older than 90 days.
5. A folder that is missing on mog, or whose rsync fails, is logged (`SKIP` or `FAIL`)
   and skipped. The other folders still run. The script then exits non-zero, so the
   Gotify alert fires. On 2026-12-20 the run stopped at `Photography` (renamed to
   `Photos` on Titan) and skipped every folder after it; this is the fix.

The folder list is the backup policy in `~/git/home/docs/storage.md`. When Titan's
layout changes (for example `vesper` and `data` moving to `Projects/`), change the list
and the home page in the same change. A renamed folder leaves its old mirror behind on
Jeanne (for example `titan-backup/Photography`): the script never deletes it. Remove it
by hand once the new name is backed up.

Settings come from environment variables with defaults: `TITAN_BACKUP_HOST` (mog),
`TITAN_BACKUP_SRC`, `TITAN_BACKUP_POOL`, `TITAN_BACKUP_DST`, and
`TITAN_BACKUP_RETAIN_DAYS` (90).

`.deleted` stays for now. Plan: once restic has run well past 2027-03-06 (90 days of
snapshots), drop `--backup-dir` and the `.deleted` pruning from the mirror script.

### Restic repository and password

Settings, all in `TitanBackupModule` (`hosts/linux/terra/main.py` can override them):

- `repository` (default `/mnt/jeanne/restic/titan`): the only place the repository is
  set. It goes into every unit as `RESTIC_REPOSITORY`. An append-only `rest-server` is
  not decided yet; switching to one is this one setting, a `rest:` URL.
- `password_file` (default `/home/danny/.config/titan-backup/restic-password`): read as
  `RESTIC_PASSWORD_FILE`. The deploy creates the folder (mode 700) but not the file.
  TODO: once this works, move the password to sops in this repo.

Without the password file (or with one that others can read), every restic step fails
with a message naming the file, and alerts. The mirror still runs. The units never run
`restic init`: a missing repository fails with a message that says to run it.

One-time setup on terra, as `danny`:

```sh
mkdir -p ~/.config/titan-backup && chmod 700 ~/.config/titan-backup
(umask 077; openssl rand -base64 32 > ~/.config/titan-backup/restic-password)
# Store a copy of the password somewhere safe: without it the snapshots are unreadable.
just terra   # from ~/git/dotfiles
restic -r /mnt/jeanne/restic/titan \
  --password-file ~/.config/titan-backup/restic-password init
```

### Running and checking

- Mirror and snapshot now: `sudo systemctl start titan-backup-snapshot` (it starts
  `titan-backup` first). Mirror only: `sudo systemctl start titan-backup`.
- Logs: `journalctl -u titan-backup -u titan-backup-snapshot`.
- Timers: `systemctl list-timers 'titan-backup*'`.
- Snapshots:
  `restic -r /mnt/jeanne/restic/titan --password-file ~/.config/titan-backup/restic-password snapshots`.
- Other steps by hand: `sudo systemctl start titan-backup-restore-test` (or `-prune`,
  `-stale`).
- Restore a file: `restic ... restore latest --target /mnt/jeanne/restore-tmp --include
  '<path>'`, or `restic ... dump latest '<path>' > file`.

Deploy with `just terra`. Tests: `python3 -m unittest tests.test_titan_backup` (the
restic tests run when `restic` is on PATH, for example `nix shell nixpkgs#restic -c ...`).
