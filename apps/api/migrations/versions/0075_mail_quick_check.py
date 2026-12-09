"""A quick check for new mail every couple of minutes, between the full syncs.

- mail_accounts.quick_checked_at: when Gmail's history was last asked for new mail by a quick
  check. quick_check_after: no quick check before this time (set when Gmail says "too many
  requests"). Both empty for existing mailboxes.
- mail_checks_due(seconds): the scheduler's view (ids only) of mailboxes due a quick check:
  connected, not paused, synced at least once (before that the full sync is due anyway), not
  resting, and not checked within the given seconds. Owned by careeros_notify, callable only by
  careeros_queue, like mail_syncs_due().
"""

from alembic import op

revision = "0075"
down_revision = "0074"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE mail_accounts
  ADD COLUMN quick_checked_at timestamptz,
  ADD COLUMN quick_check_after timestamptz;
GRANT UPDATE (quick_checked_at, quick_check_after) ON mail_accounts TO careeros_app;
GRANT SELECT (quick_checked_at, quick_check_after) ON mail_accounts TO careeros_notify;

CREATE FUNCTION mail_checks_due(p_every_seconds int)
RETURNS TABLE (workspace_id uuid, user_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT a.workspace_id, a.user_id FROM mail_accounts a
  WHERE NOT a.needs_reconnect AND NOT a.paused AND a.last_sync_at IS NOT NULL
    AND (a.quick_check_after IS NULL OR a.quick_check_after <= now())
    AND (a.quick_checked_at IS NULL
         OR a.quick_checked_at <= now() - make_interval(secs => p_every_seconds))
$$;
REVOKE ALL ON FUNCTION mail_checks_due(int) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION mail_checks_due(int) TO careeros_queue;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA public TO careeros_notify;
ALTER FUNCTION mail_checks_due(int) OWNER TO careeros_notify;
REVOKE CREATE ON SCHEMA public FROM careeros_notify;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
