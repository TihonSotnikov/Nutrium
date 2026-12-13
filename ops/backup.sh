#!/usr/bin/env bash
set -euo pipefail
umask 077

force=0
if [[ ${1:-} == --force ]]; then
  force=1
  shift
fi
if (( $# )); then
  printf 'Usage: %s [--force]\n' "$0" >&2
  exit 2
fi

: "${NUTRIUM_BACKUP_DIR:?Set the private backup directory}"
: "${NUTRIUM_AGE_RECIPIENT:?Set the public age recipient}"
budget=100000000
reserve=$((256 * 1024 * 1024))
directory=$NUTRIUM_BACKUP_DIR

fail() {
  printf 'Nutrium backup warning: %s\n' "$*" >&2
  exit 1
}

[[ -d "$directory" && ! -L "$directory" ]] || fail "backup directory is unavailable"
[[ $(stat -c '%a:%u' "$directory") == "700:$(id -u)" ]] ||
  fail "backup directory must be private and owned by the backup operator"
exec 9>"$directory/.lock"
flock -n 9 || fail "another backup is in progress"
shopt -s nullglob

# Remove only abandoned temporary files from previous runs, with the lock held.
temporary_files=("$directory"/.nutrium-*.partial)
if (( ${#temporary_files[@]} )); then
  rm -f -- "${temporary_files[@]}"
fi
stamp=$(date -u +%Y%m%dT%H%M%SZ)
today=("$directory"/nutrium-"${stamp%%T*}"T*.dump.age)
if (( ! force && ${#today[@]} )); then
  printf 'Nutrium backup already exists for this UTC day.\n'
  exit 0
fi

space=$(df -PB1 "$directory" | awk 'NR == 2 {print $4}')
[[ "$space" =~ ^[0-9]+$ ]] || fail "could not determine available disk space"
(( space >= budget + reserve + 1 )) ||
  fail "skipped: only $space bytes free; need $((budget + reserve + 1)) for the temporary archive and disk reserve"

temporary=$(mktemp "$directory/.nutrium-XXXXXX.partial")
trap 'rm -f -- "$temporary"' EXIT
# Cap temporary disk consumption even if the database grows during the dump.
if ! docker compose exec -T database pg_dump -U nutrium -Fc nutrium |
  age -r "$NUTRIUM_AGE_RECIPIENT" | head -c "$((budget + 1))" > "$temporary"; then
  fail "dump, encryption, or write failed; previous backups were retained"
fi

size=$(stat -c '%s' "$temporary")
(( size > 0 && size <= budget )) ||
  fail "archive empty or over the $budget-byte budget; previous backups were retained"
backup="$directory/nutrium-$stamp.dump.age"
sync -f "$temporary"
mv -T -- "$temporary" "$backup"
sync -f "$directory"

# Retention runs only after the new encrypted archive is atomically published.
# Filenames sort by UTC creation time, so iterate newest-first.
export LC_ALL=C
archives=("$directory"/nutrium-????????T??????Z.dump.age)
retained=0
used=0
retention_full=0
for (( index=${#archives[@]} - 1; index >= 0; index-- )); do
  archive=${archives[index]}
  bytes=$(stat -c '%s' "$archive")
  if (( !retention_full && retained < 3 && used + bytes <= budget )); then
    (( retained += 1, used += bytes ))
  else
    retention_full=1
    rm -- "$archive"
  fi
done
sync -f "$directory"
printf 'Nutrium backup saved: %s bytes. Retained: %s archives, %s bytes.\n' "$size" "$retained" "$used"
