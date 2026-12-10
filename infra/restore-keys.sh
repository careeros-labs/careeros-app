#!/usr/bin/env bash
# After a restore (docs/deploy.md, "Back up and restore"), before the app starts: remove the keys of
# people the main file does not have, and shred again every person key that the keys file brought
# back for a person whose key was shredded later. key_shreds (in the main file) lists them. CO-PRIV-04, docs/decisions/keys-out-of-backups.md.
# Run it as the database superuser: row security hides the keys from every other role, and the
# update would then change nothing without a word. It stops instead, and it also stops if any
# shredded person still has a key afterwards.
# Usage: infra/restore-keys.sh <database-url>
set -euo pipefail

url="${1:-}"
if [ -z "$url" ]; then
  echo "usage: restore-keys.sh <database-url> (no default: the default database is the live one)" >&2
  exit 2
fi

psql "$url" -X -q -t -A -v ON_ERROR_STOP=1 <<'SQL'
BEGIN;
DO $$ BEGIN
  IF NOT (SELECT rolsuper FROM pg_roles WHERE rolname = current_user) THEN
    RAISE EXCEPTION 'run restore-keys.sh as the database superuser: row security hides the keys from %',
      current_user;
  END IF;
END $$;
-- The keys file is newer than the main file, so it can hold keys of people the main file does not
-- have (restored with --disable-triggers, past the foreign key). They open nothing: remove them.
WITH orphans AS (
  DELETE FROM user_keys k WHERE NOT EXISTS (SELECT 1 FROM users u WHERE u.id = k.user_id)
  RETURNING 1
)
SELECT 'keys without a person removed: ' || count(*) FROM orphans;
WITH gone AS (
  UPDATE user_keys k SET dek_wrapped = NULL, destroyed_at = s.shredded_at
    FROM key_shreds s
   WHERE k.user_id = s.user_id AND k.dek_wrapped IS NOT NULL
  RETURNING 1
)
SELECT 'keys shredded again: ' || count(*) FROM gone;
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM user_keys k JOIN key_shreds s USING (user_id)
              WHERE k.dek_wrapped IS NOT NULL) THEN
    RAISE EXCEPTION 'a shredded person still has a key: nothing was changed';
  END IF;
END $$;
COMMIT;
SQL
