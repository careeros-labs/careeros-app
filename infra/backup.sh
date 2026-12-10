#!/usr/bin/env bash
# Database backup: one dated pg_dump, encrypted with age before it touches the disk; keeps the newest
# 7 daily and 4 weekly files. The person keys (user_keys rows) are left out of it and go to a file of
# their own, kept 7 days only, so a deleted person's key is gone from every backup within a week
# (CO-PRIV-04, docs/decisions/keys-out-of-backups.md). A restore needs a main file AND the newest
# keys file. The server holds only the public key; the private key stays on a founder's
# Mac, so a stolen server or backup file shows nothing. Restore: docs/deploy.md, "Back up and restore".
# Cron example (every night at 02:30, as a user in the docker group):
#   30 2 * * * /home/ubuntu/careeros-app/infra/backup.sh >> /home/ubuntu/careeros-backup.log 2>&1
set -euo pipefail

backup_dir="${BACKUP_DIR:-$HOME/careeros-backups}"
day="$(date +%F)"
week="$(date +%G-W%V)"
cd "$(dirname "$0")" # so docker compose finds compose.yaml and .env
recipient="${CAREEROS_BACKUP_AGE_RECIPIENT:-$(sed -n 's/^CAREEROS_BACKUP_AGE_RECIPIENT=//p' .env 2>/dev/null || true)}"
: "${recipient:?set CAREEROS_BACKUP_AGE_RECIPIENT in infra/.env (docs/deploy.md)}"

umask 077 # only this user may read the files
mkdir -p "$backup_dir/daily" "$backup_dir/weekly" "$backup_dir/daily-keys"
partial="$backup_dir/daily/.partial-$day"
keys_partial="$backup_dir/daily-keys/.partial-$day"
trap 'rm -f "$partial" "$keys_partial"' EXIT

# Passes the stream on only if it starts like a pg_dump -Fc file ("PGDMP"). dd reads exactly 5 bytes,
# so nothing after them is lost.
check_dump_header() {
  local header
  header="$(dd bs=1 count=5 2>/dev/null)"
  if [ "$header" != PGDMP ]; then
    echo "backup stopped: the database dump does not start with PGDMP" >&2
    return 1
  fi
  printf '%s' "$header"
  cat
}

# -Fc is pg_dump's own compressed format. The plain dump only ever exists inside this pipe.
docker compose exec -T postgres sh -c \
  'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc --exclude-table-data=user_keys' |
  check_dump_header | age -r "$recipient" >"$partial"
[ -s "$partial" ] # pipefail already stopped us if pg_dump or age failed
# The keys AFTER the main file: every key a sealed value in it needs already existed, and a key
# shredded in between is simply missing here.
docker compose exec -T postgres sh -c \
  'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc --data-only -t user_keys' |
  check_dump_header | age -r "$recipient" >"$keys_partial"
[ -s "$keys_partial" ]
mv "$partial" "$backup_dir/daily/careeros-$day.dump.age"
cp "$backup_dir/daily/careeros-$day.dump.age" "$backup_dir/weekly/careeros-$week.dump.age"
mv "$keys_partial" "$backup_dir/daily-keys/careeros-keys-$day.dump.age"

# Keep the newest $2 backups in folder $1. File names sort by date.
prune() {
  find "$1" -maxdepth 1 -name 'careeros-*.dump.age' | sort -r | tail -n +"$(($2 + 1))" |
    while read -r old; do rm -f -- "$old"; done
}
prune "$backup_dir/daily" 7
prune "$backup_dir/weekly" 4
prune "$backup_dir/daily-keys" 7 # never a weekly copy: a shredded key must age out in a week
echo "$(date -u +%FT%TZ) backup written: careeros-$day.dump.age"
