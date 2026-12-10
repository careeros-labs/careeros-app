"""Web push for the installed web app (book architecture/data.md `push_subscriptions`, CO-UX-09).

One row per browser that said yes to notifications. `endpoint` is the push service address the
server posts to; the browser's two keys (p256dh, auth) are sealed with the person's data key, since
whoever holds them can write into that browser's notices. A row goes when the push service answers
that the address is gone (404 or 410), or with the account (ON DELETE CASCADE).

Personal rows: the workspace policy plus a RESTRICTIVE person_only policy (like 0118), so a
teammate never reads or removes them. The unique (user_id, endpoint) index also serves lookups by
person.
"""

from alembic import op

revision = "0122"
down_revision = "0119"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE push_subscriptions (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  endpoint text NOT NULL CHECK (length(endpoint) <= 2000 AND endpoint LIKE 'https://%'),
  p256dh_enc bytea NOT NULL,
  auth_enc bytea NOT NULL,
  user_agent_label text CHECK (length(user_agent_label) <= 40),
  created_at timestamptz NOT NULL DEFAULT now(),
  last_ok_at timestamptz,
  failed_count int NOT NULL DEFAULT 0,
  UNIQUE (user_id, endpoint)
);

ALTER TABLE push_subscriptions ENABLE ROW LEVEL SECURITY;
ALTER TABLE push_subscriptions FORCE ROW LEVEL SECURITY;
CREATE POLICY push_subscriptions_self ON push_subscriptions
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON push_subscriptions AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT, DELETE ON push_subscriptions TO careeros_app;
GRANT UPDATE (p256dh_enc, auth_enc, user_agent_label, last_ok_at, failed_count)
  ON push_subscriptions TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
