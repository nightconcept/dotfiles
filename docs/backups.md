# Backups and terra's storage arrays

This page covers the code. Where data is meant to live, and why, is in the home repo:
`~/git/home/docs/storage.md`. The plan and its history are in
`~/git/home/docs/plans/titan-backup-and-layout.md`.

## Terra's arrays

`modules/linux/programs/storage.py` mounts both RAID5 arrays on terra through fstab, by
UUID:

| Mount | Array | Role (set in home) |
|---|---|---|
| `/mnt/jeanne` | md0, 15 TB | Backup of Titan's essential folders |
| `/mnt/lancelot` | md1, 7.3 TB | Cold storage for Vesper data, AI data, and archived caches |

## titan-backup

Module: `modules/linux/programs/titan_backup/` (`TitanBackupModule`), deployed by
`hosts/linux/terra/main.py`.

What it installs:

- `/usr/local/bin/titan-backup`, from `titan-backup.sh`.
- `titan-backup.service`: a oneshot run as `danny` at idle I/O priority. It needs
  `/mnt/jeanne` mounted.
- `titan-backup.timer`: Sundays at 05:00, `Persistent=true`. That is after mog's SnapRAID
  sync (02:30 to 02:55) and outside rotom's 23:00 to 04:00 GPU window.
- `titan-backup-alert.service`: posts to Gotify on failure. It needs a token in
  `/etc/titan-backup/gotify.token` (root only) and exits quietly without one.

What the script does:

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

Deploy with `just terra`. Run it by hand with `sudo systemctl start titan-backup`, and
read the log with `journalctl -u titan-backup`.
