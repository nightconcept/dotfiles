#!/usr/bin/env bash
# Pull of Titan's essential folders from mog to Jeanne. Docs: docs/backups.md.
# Policy (which folders, why): ~/git/home/docs/storage.md. Keep the two in step.
#
# Reads Titan on mog's local disk over SSH, never over SMB. --delete keeps the mirror
# exact; --backup-dir keeps every file Titan deleted or changed for RETAIN_DAYS days.
#
# A folder that is missing on mog, or whose rsync fails, is logged and skipped: the
# other folders still run, and the script exits non-zero at the end so the failure
# alert fires.
set -euo pipefail

src_host=${TITAN_BACKUP_HOST:-mog}
src_root=${TITAN_BACKUP_SRC:-/export/titan}
pool=${TITAN_BACKUP_POOL:-/srv/mergerfs/pool0}
dst=${TITAN_BACKUP_DST:-/mnt/jeanne/titan-backup}
retain_days=${TITAN_BACKUP_RETAIN_DAYS:-90}
folders=(Backups Personal Photos Books Music Audiobooks Comics Software data vesper
  Podcasts Sports aurral)
stamp=$(date +%F)

# Extra rsync excludes per folder, anchored at the folder's root.
# Photos/immich is Immich's own library (thumbnails, encoded video, its database dumps).
declare -A folder_excludes=(
  [Photos]='/immich/'
)

# Never write to the root disk if Jeanne is not mounted.
mountpoint -q /mnt/jeanne || { echo "titan-backup: /mnt/jeanne is not mounted" >&2; exit 1; }

# Never mirror an empty source: an unmounted pool would make --delete wipe the backup.
ssh -o BatchMode=yes "$src_host" "mountpoint -q '$pool' && test -d '$src_root/Backups'" \
  || { echo "titan-backup: Titan's pool is not mounted on $src_host" >&2; exit 1; }

mkdir -p "$dst/.deleted"
missing=()
failed=()
for folder in "${folders[@]}"; do
  if ! ssh -o BatchMode=yes "$src_host" "test -d '$src_root/$folder'"; then
    echo "titan-backup: SKIP $folder: $src_host:$src_root/$folder does not exist" >&2
    missing+=("$folder")
    continue
  fi
  echo "titan-backup: $folder"
  excludes=(--exclude='.Trash-*/')
  if [[ -n ${folder_excludes[$folder]:-} ]]; then
    excludes+=(--exclude="${folder_excludes[$folder]}")
  fi
  if ! rsync -aH --numeric-ids --delete --partial --info=stats1 \
    --backup --backup-dir="$dst/.deleted/$stamp/$folder" \
    "${excludes[@]}" \
    "$src_host:$src_root/$folder/" "$dst/$folder/"; then
    echo "titan-backup: FAIL $folder: rsync exited non-zero" >&2
    failed+=("$folder")
  fi
done

find "$dst/.deleted" -mindepth 1 -maxdepth 1 -type d -mtime "+$retain_days" -print -exec rm -rf {} +

if (( ${#missing[@]} + ${#failed[@]} > 0 )); then
  echo "titan-backup: finished with errors. missing: ${missing[*]:-none}; failed: ${failed[*]:-none}" >&2
  exit 1
fi
echo "titan-backup: done"
