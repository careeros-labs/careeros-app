"""Mail sync reads sent mail and the last 12 months; kept job mail stays until the person says.

- mail_messages.direction: 'received', or 'sent' for job mail the person sent (kept with no text
  at all; its from_address is who it went to, the other side of the talk). Existing rows are
  received mail. The (workspace, user, from_address, received_at) index finds the last contact
  with an address for each listed mail.
- mail_accounts.backfill_ids: the 12-month listing still to read, oldest first, apart from
  pending_ids (new mail from history), so new mail is read first in every run and the history id
  moves while older mail is still being read. backfill_total: how many the listing found, kept
  until all are read, so Settings shows how far reading older mail has got. mail_syncs_due() now
  also counts a mailbox with backfill ids left as due.
- mail_accounts.keep_days: how long kept job mail stays, counted from when CareerOS stored it
  (created_at, so a year-old mail read today gets the whole time). Empty = until the person
  deletes it, the default; 90 or 365 when they chose that. The new mail_forget_by_keep_time()
  deletes only for people who chose a time, and only rows older than it by created_at (index
  below). The old mail_forget_old() (0040: everybody's mail older than 90 days) is replaced here
  by a version that deletes nothing and returns 0, so a server that still calls it, or new code on
  a database before this migration, can never run the 90-day delete (owner rule: never delete mail).
  The new code calls only the new name: on an old database that fails ("function does not exist")
  and deletes nothing.
- mail_suggestions may propose 'applied': the person wrote about a job they had only saved. The
  wider check is added NOT VALID here and validated in 0155.
- The new indexes on mail_messages are built under the ACCESS EXCLUSIVE lock that ALTER TABLE
  already holds until commit; the table holds one row per kept job mail per person.
- Only careeros_notify may replace its own functions, so they are made as careeros_notify.
"""

from alembic import op

revision = "0154"
down_revision = "0153"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE mail_messages ADD COLUMN direction text NOT NULL DEFAULT 'received'
  CHECK (direction IN ('received', 'sent'));
-- squawk-ignore require-concurrent-index-creation
CREATE INDEX mail_messages_contact_idx
  ON mail_messages (workspace_id, user_id, from_address, received_at);
-- squawk-ignore require-concurrent-index-creation
CREATE INDEX mail_messages_created_idx ON mail_messages (created_at);

ALTER TABLE mail_accounts
  ADD COLUMN backfill_ids text[] NOT NULL DEFAULT '{}' CHECK (cardinality(backfill_ids) <= 20000),
  ADD COLUMN backfill_total int CHECK (backfill_total BETWEEN 0 AND 20000),
  ADD COLUMN keep_days int CHECK (keep_days IN (90, 365));
GRANT UPDATE (backfill_ids, backfill_total, keep_days) ON mail_accounts TO careeros_app;
GRANT SELECT (backfill_ids, keep_days) ON mail_accounts TO careeros_notify;
GRANT SELECT (workspace_id, user_id, created_at) ON mail_messages TO careeros_notify;

-- Replaced at once by a wider check in the same transaction: every old value still passes.
-- squawk-ignore ban-drop-constraint
ALTER TABLE mail_suggestions DROP CONSTRAINT mail_suggestions_proposed_stage_check;
ALTER TABLE mail_suggestions ADD CONSTRAINT mail_suggestions_proposed_stage_check
  CHECK (proposed_stage IN (
    'submitted_by_vendor', 'applied', 'assessment', 'interview', 'offer', 'rejected'
  )) NOT VALID;

GRANT CREATE ON SCHEMA public TO careeros_notify;
SET LOCAL ROLE careeros_notify;
CREATE OR REPLACE FUNCTION mail_syncs_due(p_every_minutes int)
RETURNS TABLE (workspace_id uuid, user_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT a.workspace_id, a.user_id FROM mail_accounts a
  WHERE NOT a.needs_reconnect AND NOT a.paused
    AND (a.last_sync_at IS NULL
         OR a.sync_requested_at > a.last_sync_at
         OR cardinality(a.pending_ids) > 0
         OR cardinality(a.backfill_ids) > 0
         OR a.last_sync_at <= now() - make_interval(mins => p_every_minutes))
$$;
CREATE FUNCTION mail_forget_by_keep_time() RETURNS int
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  WITH gone AS (DELETE FROM mail_messages m USING mail_accounts a
                WHERE a.workspace_id = m.workspace_id AND a.user_id = m.user_id
                  AND a.keep_days IS NOT NULL
                  AND m.created_at < now() - make_interval(days => a.keep_days)
                RETURNING 1)
  SELECT count(*)::int FROM gone
$$;
REVOKE ALL ON FUNCTION mail_forget_by_keep_time() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION mail_forget_by_keep_time() TO careeros_queue;
-- Same signature, owner and grants as 0040, but it deletes nothing.
CREATE OR REPLACE FUNCTION mail_forget_old() RETURNS int
LANGUAGE sql VOLATILE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT 0
$$;
SET LOCAL ROLE careeros_owner;
REVOKE CREATE ON SCHEMA public FROM careeros_notify;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
