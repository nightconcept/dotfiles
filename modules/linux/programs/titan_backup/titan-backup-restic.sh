#!/usr/bin/env bash
# Restic history of the titan-backup mirror on Jeanne. Docs: docs/backups.md.
#
# Usage: titan-backup-restic {backup|forget|check|restore-test|stale-check}
#
# The repository is never created here. Danny runs `restic init` once by hand
# (docs/backups.md). Every command stops with a clear message when the password
# file or the repository is missing.
#
# TODO: once this works, move the password from the local file to sops in dotfiles.
set -euo pipefail

export RESTIC_REPOSITORY=${RESTIC_REPOSITORY:-/mnt/jeanne/restic/titan}
export RESTIC_PASSWORD_FILE=${RESTIC_PASSWORD_FILE:-/home/danny/.config/titan-backup/restic-password}
mirror=${TITAN_BACKUP_DST:-/mnt/jeanne/titan-backup}
tag=titan-backup
stale_hours=${TITAN_BACKUP_STALE_HOURS:-36}
restore_files=${TITAN_BACKUP_RESTORE_FILES:-20}
restore_parent=${TITAN_BACKUP_RESTORE_PARENT:-/mnt/jeanne}
# Wait for another restic run (a snapshot during the weekly prune) instead of failing.
lock_wait=${TITAN_BACKUP_LOCK_WAIT:-2h}

log() { echo "titan-backup-restic: $*"; }
die() { echo "titan-backup-restic: $*" >&2; exit 1; }

require_repository() {
  if [[ ! -e $RESTIC_PASSWORD_FILE ]]; then
    die "password file $RESTIC_PASSWORD_FILE is missing. Create it (mode 600) as in docs/backups.md."
  fi
  if [[ ! -r $RESTIC_PASSWORD_FILE ]]; then
    die "password file $RESTIC_PASSWORD_FILE is not readable by $(id -un)."
  fi
  local mode
  mode=$(stat -c %a "$RESTIC_PASSWORD_FILE")
  if [[ $mode != 600 && $mode != 400 ]]; then
    die "password file $RESTIC_PASSWORD_FILE has mode $mode; run: chmod 600 $RESTIC_PASSWORD_FILE"
  fi
  if ! restic --no-lock cat config >/dev/null 2>&1; then
    die "no restic repository at $RESTIC_REPOSITORY (or the password is wrong). Run restic init once as in docs/backups.md."
  fi
}

cmd_backup() {
  [[ -d $mirror ]] || die "mirror $mirror does not exist"
  log "snapshot of $mirror to $RESTIC_REPOSITORY"
  # .deleted is the mirror's own 90-day history; restic keeps history itself.
  restic backup --retry-lock "$lock_wait" --tag "$tag" --exclude "$mirror/.deleted" "$mirror"
}

cmd_forget() {
  log "forget and prune: 30 daily, 13 weekly"
  restic forget --retry-lock "$lock_wait" --tag "$tag" \
    --keep-daily 30 --keep-weekly 13 --prune
}

cmd_check() {
  log "check with 5% of the data read"
  restic check --retry-lock "$lock_wait" --read-data-subset=5%
}

# Restore random files from the latest snapshot to a temporary folder on Jeanne and
# compare their sha256 with the mirror. A file that changed in the mirror since the
# snapshot (size or mtime differ) is skipped, not counted as a failure.
cmd_restore_test() {
  local list snapshot_id tested=0 bad=0 skipped=0
  # Global, so the EXIT trap still sees it after this function returns.
  restore_tmp=$(mktemp -d "$restore_parent/titan-restore-test.XXXXXX")
  trap 'rm -rf "$restore_tmp"' EXIT

  snapshot_id=$(restic snapshots --retry-lock "$lock_wait" --tag "$tag" --latest 1 --json \
    | jq -r 'max_by(.time) | .short_id // empty')
  [[ -n $snapshot_id ]] || die "no snapshot tagged $tag in $RESTIC_REPOSITORY"
  log "restore test of $restore_files files from snapshot $snapshot_id into $restore_tmp"

  # restic ls --json prints one node per line; keep regular files that are not empty.
  list=$restore_tmp/candidates.tsv
  restic ls --retry-lock "$lock_wait" --json "$snapshot_id" \
    | jq -r 'select(.type == "file" and (.size // 0) > 0) | [.path, .size, .mtime] | @tsv' \
    | shuf -n $((restore_files * 3)) >"$list"
  [[ -s $list ]] || die "snapshot $snapshot_id lists no files"

  local path size mtime out want got live_size live_mtime
  while IFS=$'\t' read -r path size mtime; do
    (( tested < restore_files )) || break
    live_size=$(stat -c %s "$path" 2>/dev/null || echo gone)
    live_mtime=$(stat -c %Y "$path" 2>/dev/null || echo gone)
    if [[ $live_size != "$size" || $live_mtime != "$(date -d "$mtime" +%s)" ]]; then
      skipped=$((skipped + 1))
      continue
    fi
    out=$restore_tmp/file.$tested
    if ! restic dump --retry-lock "$lock_wait" "$snapshot_id" "$path" >"$out"; then
      echo "titan-backup-restic: FAIL restore $path" >&2
      bad=$((bad + 1))
    else
      want=$(sha256sum <"$path" | cut -d' ' -f1)
      got=$(sha256sum <"$out" | cut -d' ' -f1)
      if [[ $want == "$got" ]]; then
        log "ok $path"
      else
        echo "titan-backup-restic: FAIL sha256 $path (mirror $want, restored $got)" >&2
        bad=$((bad + 1))
      fi
    fi
    rm -f "$out"
    tested=$((tested + 1))
  done <"$list"

  log "restore test: $tested tested, $bad failed, $skipped skipped (changed since snapshot)"
  (( bad == 0 )) || die "restore test failed for $bad of $tested files"
  (( tested == restore_files )) || die "only $tested of $restore_files files could be tested"
}

cmd_stale_check() {
  local newest age_hours
  newest=$(restic snapshots --no-lock --tag "$tag" --latest 1 --json \
    | jq -r 'max_by(.time) | .time // empty')
  [[ -n $newest ]] || die "no snapshot tagged $tag in $RESTIC_REPOSITORY"
  age_hours=$(( ($(date +%s) - $(date -d "$newest" +%s)) / 3600 ))
  if (( age_hours >= stale_hours )); then
    die "newest snapshot is ${age_hours} h old ($newest), over the ${stale_hours} h limit"
  fi
  log "newest snapshot is ${age_hours} h old ($newest)"
}

case ${1:-} in
  backup) require_repository; cmd_backup ;;
  forget) require_repository; cmd_forget ;;
  check) require_repository; cmd_check ;;
  restore-test) require_repository; cmd_restore_test ;;
  stale-check) require_repository; cmd_stale_check ;;
  *) die "usage: titan-backup-restic {backup|forget|check|restore-test|stale-check}" ;;
esac
