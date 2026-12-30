#!/usr/bin/env bash
# Copy files from terra to Titan, then prove the copies match. Docs: docs/network.md.
#
# Writes to mog's disk over SSH, never over SMB. rsync gives a file its final name only
# when it is complete, and the second pass reads both sides again to compare checksums.
set -euo pipefail

remote=${TITAN_COPY_REMOTE:-mog:/export/titan}
tries=${TITAN_COPY_TRIES:-5}
wait=${TITAN_COPY_WAIT:-15}

usage() {
  echo "Usage: titan-copy SOURCE... /mnt/titan/DEST"
  echo "SOURCE/ copies the folder's contents; SOURCE copies the folder itself."
}

case ${1:-} in -h | --help) usage; exit 0 ;; esac
[ $# -ge 2 ] || { usage >&2; exit 2; }

dest=${*: -1}
sources=("${@:1:$#-1}")
path=$(realpath -ms -- "$dest")
case $path in
  /mnt/titan/*) ;;
  *) echo "titan-copy: the destination must be a folder or file in /mnt/titan" >&2; exit 2 ;;
esac
target=$remote${path#/mnt/titan}
case $dest in */) target+=/ ;; esac

args=()
for source in "${sources[@]}"; do
  [ -e "$source" ] || { echo "titan-copy: $source does not exist" >&2; exit 2; }
  # Absolute, so rsync cannot read a name with a colon as a host.
  absolute=$(realpath -ms -- "$source")
  case $source in */ | */. | .) absolute+=/ ;; esac
  args+=("$absolute")
done

# Written over SSH, these names are legal, but every SMB client (Plex, Sonarr) sees
# them garbled, such as ALN69S~I.
bad=$(
  for source in "${args[@]}"; do
    case $source in */) depth=1 ;; *) depth=0 ;; esac
    find "$source" -mindepth "$depth" \
      \( -name '*[:?"*<>|\\]*' -o -name '*.' -o -name '* ' \) -print
  done
  grep -E '[:?"*<>|\\]|[. ](/|$)' <<<"$path" || true
)
if [ -n "$bad" ]; then
  echo "titan-copy: rename these first; SMB cannot show : ? \" * < > | \\ or a final dot or space:" >&2
  echo "$bad" >&2
  exit 2
fi

options=(--recursive --links --secluded-args --timeout=120
  -e "ssh -o BatchMode=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=4")

for ((try = 1; ; try++)); do
  status=0
  rsync "${options[@]}" --times --chmod=D775,F664 --mkpath --partial-dir=.titan-copy-partial \
    --info=progress2 "${args[@]}" "$target" || status=$?
  [ "$status" -ne 0 ] || break
  if [ "$try" -ge "$tries" ]; then
    echo "titan-copy: FAILED after $try tries; the copy is not complete" >&2
    exit 1
  fi
  echo "titan-copy: try $try failed; trying again in $wait seconds" >&2
  sleep "$wait"
done

echo "titan-copy: copied; comparing checksums"
if ! changes=$(rsync "${options[@]}" --checksum --dry-run --out-format='%i %n' "${args[@]}" "$target"); then
  echo "titan-copy: FAILED: the checksum check did not finish" >&2
  exit 1
fi
# Lines that start with a dot differ only in times or modes, not in contents.
if different=$(grep '^[^.]' <<<"$changes"); then
  echo "titan-copy: FAILED: these do not match on Titan:" >&2
  echo "$different" >&2
  exit 1
fi
echo "titan-copy: verified; every file matches"
