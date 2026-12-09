"""Export all my data, and delete my account after a 30-day grace period.

Number 0020 follows 0017 here because 0018 and 0019 belong to another branch; renumber at merge if
needed (and set down_revision to the newest migration then).

`account_exports`: one row per request; the worker seals the finished file with the person's data
key, and it can be fetched for 24 hours. `account_deletions`: a request waits 30 days (the person
can cancel); then the worker erases the person. The row has no foreign key on purpose: once done
it is the deletion tombstone (IDs and times only, no personal data), so the deletion can be
replayed after a backup restore.

The scheduler's list of due work and the sweep of expired export files cover everyone, so only
careeros_queue (the scheduler's role) may call them, never the API's careeros_app. Asking to
delete also ends the person's extension sign-ins at once (book security.md §4.1).

The app may not delete people, workspaces or consents. Erasing goes through account_erase(), a
SECURITY DEFINER function owned by careeros_auth that only erases the signed-in scope's own person
and only when their request is due and not cancelled. Rows of every other table go with the
person by ON DELETE CASCADE.
"""

from alembic import op

revision = "0020"
down_revision = "0019"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE account_exports (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  requested_at timestamptz NOT NULL DEFAULT now(),
  ready_at timestamptz,
  expires_at timestamptz,
  body_enc bytea
);
CREATE INDEX account_exports_user_idx ON account_exports (user_id, requested_at);
CREATE INDEX account_exports_waiting_idx ON account_exports (requested_at) WHERE ready_at IS NULL;

CREATE TABLE account_deletions (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL,
  user_id uuid NOT NULL,
  requested_at timestamptz NOT NULL DEFAULT now(),
  due_at timestamptz NOT NULL DEFAULT now() + interval '30 days',
  cancelled_at timestamptz,
  done_at timestamptz
);
CREATE UNIQUE INDEX account_deletions_open_key ON account_deletions (user_id)
  WHERE cancelled_at IS NULL AND done_at IS NULL;
CREATE INDEX account_deletions_due_idx ON account_deletions (due_at)
  WHERE cancelled_at IS NULL AND done_at IS NULL;

ALTER TABLE account_exports ENABLE ROW LEVEL SECURITY;
ALTER TABLE account_exports FORCE ROW LEVEL SECURITY;
ALTER TABLE account_deletions ENABLE ROW LEVEL SECURITY;
ALTER TABLE account_deletions FORCE ROW LEVEL SECURITY;
CREATE POLICY account_exports_self ON account_exports
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));
CREATE POLICY account_deletions_self ON account_deletions
  USING (user_id = (SELECT app_user_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON account_exports TO careeros_app;
GRANT UPDATE (ready_at, expires_at, body_enc) ON account_exports TO careeros_app;
-- The app may not choose the dates, so the 30 days cannot be cut short; it may only cancel.
GRANT SELECT ON account_deletions TO careeros_app;
GRANT INSERT (workspace_id, user_id) ON account_deletions TO careeros_app;
GRANT UPDATE (cancelled_at) ON account_deletions TO careeros_app;

CREATE POLICY auth_all ON account_deletions TO careeros_auth USING (true) WITH CHECK (true);
CREATE POLICY auth_all ON account_exports TO careeros_auth USING (true) WITH CHECK (true);
GRANT SELECT, UPDATE ON account_deletions TO careeros_auth;
GRANT SELECT ON account_exports TO careeros_auth;
GRANT UPDATE (body_enc) ON account_exports TO careeros_auth;
GRANT DELETE ON users, workspaces, memberships, auth_identities, sessions, magic_link_tokens
  TO careeros_auth;

-- The scheduler's list of work, across people: IDs only.
CREATE FUNCTION account_work_due(p_export_window interval)
RETURNS TABLE (kind text, id uuid, workspace_id uuid, user_id uuid)
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT 'export', e.id, e.workspace_id, e.user_id FROM account_exports e
  WHERE e.ready_at IS NULL AND e.requested_at > now() - p_export_window
  UNION ALL
  SELECT 'delete', d.id, d.workspace_id, d.user_id FROM account_deletions d
  WHERE d.cancelled_at IS NULL AND d.done_at IS NULL AND d.due_at <= now()
$$;

-- An export file is a full copy of one person's data: once its 24 hours are over it is wiped.
CREATE FUNCTION account_exports_expire() RETURNS bigint
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  WITH wiped AS (
    UPDATE account_exports SET body_enc = NULL
    WHERE expires_at <= now() AND body_enc IS NOT NULL
    RETURNING 1)
  SELECT count(*) FROM wiped
$$;

-- On a deletion request: the scope's own connected apps (the extension) lose access at once.
CREATE FUNCTION account_revoke_grants() RETURNS void
LANGUAGE sql SECURITY DEFINER SET search_path = public, pg_temp AS $$
  UPDATE oauth_grants SET revoked_at = now()
  WHERE user_id = (SELECT app_user_id()) AND revoked_at IS NULL
$$;

-- Erases the scope's own person when their request is due. Consents, keys and every other row go
-- by ON DELETE CASCADE; sign-in links are keyed by email, so they are deleted by email.
CREATE FUNCTION account_erase(p_deletion uuid) RETURNS boolean
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_user uuid := NULLIF(current_setting('app.user_id', true), '')::uuid;
  v_workspace uuid;
BEGIN
  SELECT d.workspace_id INTO v_workspace FROM account_deletions d
  WHERE d.id = p_deletion AND d.user_id = v_user AND d.cancelled_at IS NULL
    AND d.done_at IS NULL AND d.due_at <= now()
  FOR UPDATE;
  IF NOT FOUND THEN
    RETURN false;
  END IF;
  DELETE FROM magic_link_tokens
  WHERE lower(email) = (SELECT lower(u.email) FROM users u WHERE u.id = v_user);
  DELETE FROM sessions WHERE user_id = v_user;
  DELETE FROM auth_identities WHERE user_id = v_user;
  DELETE FROM memberships WHERE user_id = v_user;
  DELETE FROM workspaces w WHERE w.id = v_workspace
    AND NOT EXISTS (SELECT 1 FROM memberships m WHERE m.workspace_id = w.id);
  DELETE FROM users WHERE id = v_user;
  UPDATE account_deletions SET done_at = now() WHERE id = p_deletion;
  RETURN true;
END
$$;

REVOKE ALL ON FUNCTION account_work_due(interval), account_exports_expire(), account_erase(uuid),
  account_revoke_grants() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION account_work_due(interval), account_exports_expire() TO careeros_queue;
GRANT EXECUTE ON FUNCTION account_erase(uuid), account_revoke_grants() TO careeros_app;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA public TO careeros_auth;
ALTER FUNCTION account_work_due(interval) OWNER TO careeros_auth;
ALTER FUNCTION account_exports_expire() OWNER TO careeros_auth;
ALTER FUNCTION account_erase(uuid) OWNER TO careeros_auth;
ALTER FUNCTION account_revoke_grants() OWNER TO careeros_auth;
REVOKE CREATE ON SCHEMA public FROM careeros_auth;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
