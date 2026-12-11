"""CO-FND-05: the automated-decision log (careeros-architecture architecture/data.md
`decision_log`). One row each time CareerOS decides on its own, with words built by code (never
by a model), the rules version and the inputs, so "Why?" can show it later. Rows are only added
and go with the account. A person's own rows only, also in a shared workspace (person_only).
No AI decides yet, so the model and prompt columns of the book wait until one does.
"""

from alembic import op

revision = "0225"
down_revision = "0191"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE decision_log (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('ranking', 'fit', 'ghost_flag', 'recommendation')),
  subject_type text NOT NULL CHECK (subject_type IN ('autopilot_run')),
  subject_id uuid NOT NULL,
  rules_version text NOT NULL CHECK (char_length(rules_version) BETWEEN 1 AND 60),
  reason_text text NOT NULL CHECK (char_length(reason_text) BETWEEN 1 AND 2000),
  inputs jsonb NOT NULL DEFAULT '{}',
  at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX decision_log_subject_idx
  ON decision_log (workspace_id, user_id, subject_type, subject_id, at DESC);
ALTER TABLE decision_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE decision_log FORCE ROW LEVEL SECURITY;
CREATE POLICY decision_log_own ON decision_log
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON decision_log AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
GRANT SELECT, INSERT ON decision_log TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
