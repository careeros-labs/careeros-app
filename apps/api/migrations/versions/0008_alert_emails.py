"""Alert emails: who is due a digest, one-click unsubscribe tokens, and renaming a profile.

The scheduler must find due digests across all workspaces, and an unsubscribe link works without
signing in. Both go through SECURITY DEFINER functions owned by careeros_notify, a role nobody can
log in as, so no login role ever sees another workspace's rows.
"""

from alembic import op

revision = "0008"
down_revision = "0007"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- Only the hash of the emailed token is kept; the token itself is in the email alone.
CREATE TABLE unsubscribe_tokens (
  token_hash bytea PRIMARY KEY,
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX unsubscribe_tokens_user_idx ON unsubscribe_tokens (user_id);
ALTER TABLE unsubscribe_tokens ENABLE ROW LEVEL SECURITY;
ALTER TABLE unsubscribe_tokens FORCE ROW LEVEL SECURITY;
CREATE POLICY unsubscribe_tokens_ws ON unsubscribe_tokens
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));
GRANT INSERT ON unsubscribe_tokens TO careeros_app;

GRANT UPDATE (last_sent_at) ON saved_searches TO careeros_app;
GRANT UPDATE (name) ON profiles TO careeros_app;

-- Daily means about once a day: an hour early is fine, so a digest does not drift later each day.
CREATE FUNCTION saved_search_due(frequency text, last_sent_at timestamptz) RETURNS boolean
LANGUAGE sql STABLE AS $$
  SELECT last_sent_at IS NULL OR last_sent_at <= now()
    - CASE frequency WHEN 'weekly' THEN interval '7 days' ELSE interval '1 day' END
    + interval '1 hour'
$$;

CREATE POLICY notify_read ON saved_searches FOR SELECT TO careeros_notify USING (true);
CREATE POLICY notify_read ON unsubscribe_tokens FOR SELECT TO careeros_notify USING (true);
GRANT SELECT (workspace_id, user_id, notify, frequency, last_sent_at) ON saved_searches
  TO careeros_notify;
GRANT SELECT ON unsubscribe_tokens TO careeros_notify;

CREATE FUNCTION digests_due() RETURNS TABLE (workspace_id uuid, user_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT DISTINCT s.workspace_id, s.user_id FROM saved_searches s
  WHERE s.notify AND saved_search_due(s.frequency, s.last_sent_at)
$$;

-- Links work for 90 days: the law asks for at least 30 after sending.
CREATE FUNCTION unsubscribe_owner(token_hash bytea) RETURNS TABLE (workspace_id uuid, user_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT t.workspace_id, t.user_id FROM unsubscribe_tokens t
  WHERE t.token_hash = unsubscribe_owner.token_hash AND t.created_at > now() - interval '90 days'
$$;

REVOKE ALL ON FUNCTION digests_due(), unsubscribe_owner(bytea) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION digests_due(), unsubscribe_owner(bytea) TO careeros_app;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA public TO careeros_notify;
ALTER FUNCTION digests_due() OWNER TO careeros_notify;
ALTER FUNCTION unsubscribe_owner(bytea) OWNER TO careeros_notify;
REVOKE CREATE ON SCHEMA public FROM careeros_notify;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
