#!/bin/sh
# For the served-build e2e: FastAPI serves build/client against a throwaway database, made the way the
# API tests make theirs (roles.sql, a fresh database, migrations), with test-only keys. Dev mode, so
# sign-in links land in apps/api/.outbox/. The database is dropped when Playwright stops this script.
# Usage: served-api.sh <port>
set -eu
here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../../.." && pwd)
pg_port=${PG_PORT:-5433}
db="careeros_e2e_$$_$(date +%s)"
# CI names its superuser login here; a local Homebrew Postgres needs none.
admin=${CAREEROS_TEST_ADMIN_URL:-postgresql://localhost:$pg_port/postgres}
as_role() { echo "postgresql://$1@localhost:$pg_port/$db"; }
uv="env -u VIRTUAL_ENV uv --directory $root/apps/api"

# Roles are shared by every run on this server; the lock stops two runs creating one twice.
PGOPTIONS="-c client_min_messages=warning" psql "$admin" -q -v ON_ERROR_STOP=1 \
  -c "SELECT pg_advisory_lock(hashtext('careeros_roles'))" -f "$root/infra/db/roles.sql" \
  -c "SELECT pg_advisory_unlock(hashtext('careeros_roles'))" >/dev/null
psql "$admin" -q -v ON_ERROR_STOP=1 -c "CREATE DATABASE $db OWNER careeros_owner"
trap 'psql "$admin" -q -c "DROP DATABASE IF EXISTS $db WITH (FORCE)"' EXIT
trap 'exit 143' INT TERM
# pgvector is not a trusted extension: only a superuser can add it, so not the migrations.
psql "$admin" -q -v ON_ERROR_STOP=1 -c "\\connect $db" -c "CREATE EXTENSION IF NOT EXISTS vector"

CAREEROS_MIGRATE_DATABASE_URL=$(as_role careeros_migrator) $uv run alembic upgrade head

# The CSP walk-through opens every screen inside one minute, each with the bell feed: more than
# 120 reads (the real default), so the test server allows 600.
CAREEROS_ENV=dev \
  CAREEROS_DATABASE_URL=$(as_role careeros_app) \
  CAREEROS_DATA_KEY=$(openssl rand -base64 32) \
  CAREEROS_ALLOWED_EMAILS=ravi@example.com \
  CAREEROS_LIMIT_READS_PER_USER=600 \
  CAREEROS_LIMIT_WRITES_PER_USER=200 \
  CAREEROS_PUBLIC_URL="http://localhost:$1" \
  CAREEROS_WEB_DIR="$root/apps/web/build/client" \
  $uv run uvicorn careeros_api.main:app --port "$1"
