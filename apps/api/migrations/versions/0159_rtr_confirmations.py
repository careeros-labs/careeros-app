"""The vendor's written confirmation that it submitted the person under an RTR.

One row per confirmed RTR: when the person marked it confirmed, and optionally the mail that
confirms it. No row means the person is still waiting. Undoing a confirmation deletes the row; the
RTR itself never changes. Rows are the person's own (workspace and person in the policy).
"""

from alembic import op

revision = "0159"
down_revision = "0141"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE rtr_confirmations (
  rtr_id uuid PRIMARY KEY REFERENCES rtr_records ON DELETE CASCADE,
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  confirmed_at timestamptz NOT NULL DEFAULT now(),
  mail_message_id uuid REFERENCES mail_messages ON DELETE SET NULL
);
CREATE INDEX rtr_confirmations_owner ON rtr_confirmations (workspace_id, user_id);
CREATE INDEX rtr_confirmations_mail ON rtr_confirmations (mail_message_id);

ALTER TABLE rtr_confirmations ENABLE ROW LEVEL SECURITY;
ALTER TABLE rtr_confirmations FORCE ROW LEVEL SECURITY;
CREATE POLICY rtr_confirmations_own ON rtr_confirmations
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON rtr_confirmations AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT, DELETE ON rtr_confirmations TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
