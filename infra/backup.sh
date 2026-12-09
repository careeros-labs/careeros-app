#!/usr/bin/env bash
# Database backup: one dated, compressed pg_dump; keeps the newest 7 daily and 4 weekly files.
# Run on the server from any folder. Restore steps: docs/deploy.md, "Back up and restore".
# Cron example (every night at 02:30, as a user in the docker group):
#   30 2 * * * /home/ubuntu/careeros-app/infra/backup.sh >> /home/ubuntu/careeros-backup.log 2>&1
set -euo pipefail

backup_dir="${BACKUP_DIR:-$HOME/careeros-backups}"
day="$(date +%F)"
week="$(date +%G-W%V)"
cd "$(dirname "$0")" # so docker compose finds compose.yaml and .env

umask 077 # the dump holds personal data: only this user may read it
mkdir -p "$backup_dir/daily" "$backup_dir/weekly"
partial="$backup_dir/daily/.partial-$day"
trap 'rm -f "$partial"' EXIT

# -Fc is pg_dump's own compressed format. The dump replaces nothing until pg_restore can read it.
docker compose exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' >"$partial"
docker compose exec -T postgres pg_restore --list <"$partial" >/dev/null
mv "$partial" "$backup_dir/daily/careeros-$day.dump"
cp "$backup_dir/daily/careeros-$day.dump" "$backup_dir/weekly/careeros-$week.dump"

# Keep the newest $2 dumps in folder $1. File names sort by date.
prune() {
  find "$1" -maxdepth 1 -name 'careeros-*.dump' | sort -r | tail -n +"$(($2 + 1))" |
    while read -r old; do rm -f -- "$old"; done
}
prune "$backup_dir/daily" 7
prune "$backup_dir/weekly" 4
echo "$(date -u +%FT%TZ) backup written: careeros-$day.dump"
