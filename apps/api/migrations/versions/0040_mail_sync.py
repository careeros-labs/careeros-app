"""Mail sync: the job mail kept from a connected mailbox, and which mails sent each mail job.

- mail_accounts gains the sync state: Gmail's history id, when a sync was asked for, and whether
  Google refused the token (the person must connect again; syncing stops until then).
- mail_messages: one row per job mail (vendor requirement or board alert). Other mail is never
  stored. The body and snippet are sealed with the person's data key, bound to their row; a body is
  kept at most 90 days (the sync deletes older rows).
- mail_job_sources: which mail sent a mail job (a private job of the workspace), from whom and when,
  so a card can say "3 vendors sent this, first 12 minutes ago". It keeps no mail text.
- mail_syncs_due(): the scheduler finds mailboxes due a sync across all people; owned by
  careeros_notify (nobody logs in as it), like digests_due().
- The app may delete its workspace's mail jobs (source 'mail'), only to honour "delete my mail
  data"; a job with an application is kept by the foreign key.
"""

from alembic import op

revision = "0040"
down_revision = "0032"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE mail_accounts ADD COLUMN history_id text CHECK (length(history_id) <= 40);
ALTER TABLE mail_accounts ADD COLUMN sync_requested_at timestamptz;
ALTER TABLE mail_accounts ADD COLUMN needs_reconnect boolean NOT NULL DEFAULT false;
GRANT UPDATE (last_sync_at, history_id, sync_requested_at, needs_reconnect) ON mail_accounts
  TO careeros_app;

CREATE TABLE mail_messages (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  provider_id text NOT NULL CHECK (length(provider_id) BETWEEN 1 AND 64),
  thread_id text CHECK (length(thread_id) <= 64),
  from_address text NOT NULL CHECK (length(from_address) <= 320),
  subject text NOT NULL CHECK (length(subject) <= 300),
  received_at timestamptz NOT NULL,
  kind text NOT NULL CHECK (kind IN ('vendor_requirement', 'job_alert')),
  category text CHECK (length(category) <= 40),
  snippet_enc bytea,
  body_enc bytea,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (workspace_id, provider_id)
);
CREATE INDEX mail_messages_user_idx ON mail_messages (user_id, received_at);

CREATE TABLE mail_job_sources (
  job_id uuid NOT NULL REFERENCES jobs ON DELETE CASCADE,
  provider_id text NOT NULL CHECK (length(provider_id) BETWEEN 1 AND 64),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('vendor_requirement', 'job_alert')),
  sender_name text CHECK (length(sender_name) <= 120),
  sender_email text CHECK (length(sender_email) <= 320),
  arrived_at timestamptz NOT NULL,
  PRIMARY KEY (job_id, provider_id)
);
CREATE INDEX mail_job_sources_user_idx ON mail_job_sources (user_id);
CREATE INDEX mail_job_sources_workspace_idx ON mail_job_sources (workspace_id);

ALTER TABLE mail_messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE mail_messages FORCE ROW LEVEL SECURITY;
CREATE POLICY mail_messages_own ON mail_messages
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));

ALTER TABLE mail_job_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE mail_job_sources FORCE ROW LEVEL SECURITY;
-- The jobs are the workspace's, so its members see how many vendors sent one; each person adds
-- and deletes only the rows from their own mailbox.
CREATE POLICY mail_job_sources_read ON mail_job_sources FOR SELECT
  USING (workspace_id = (SELECT app_workspace_id()));
CREATE POLICY mail_job_sources_add ON mail_job_sources FOR INSERT
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));
CREATE POLICY mail_job_sources_remove ON mail_job_sources FOR DELETE
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON mail_messages, mail_job_sources TO careeros_app;

CREATE POLICY app_mail_delete ON jobs FOR DELETE TO careeros_app
  USING (owner_workspace_id = (SELECT app_workspace_id()) AND source = 'mail');
GRANT DELETE ON jobs TO careeros_app;

CREATE POLICY notify_read ON mail_accounts FOR SELECT TO careeros_notify USING (true);
GRANT SELECT (workspace_id, user_id, last_sync_at, sync_requested_at, needs_reconnect)
  ON mail_accounts TO careeros_notify;

-- Due: never synced, asked for since the last sync, or the last sync is older than the interval.
CREATE FUNCTION mail_syncs_due(p_every_minutes int)
RETURNS TABLE (workspace_id uuid, user_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT a.workspace_id, a.user_id FROM mail_accounts a
  WHERE NOT a.needs_reconnect
    AND (a.last_sync_at IS NULL
         OR a.sync_requested_at > a.last_sync_at
         OR a.last_sync_at <= now() - make_interval(mins => p_every_minutes))
$$;
REVOKE ALL ON FUNCTION mail_syncs_due(int) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION mail_syncs_due(int) TO careeros_app;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA public TO careeros_notify;
ALTER FUNCTION mail_syncs_due(int) OWNER TO careeros_notify;
REVOKE CREATE ON SCHEMA public FROM careeros_notify;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
