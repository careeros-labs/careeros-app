"""Hiring signals a person notes themselves (plan row C14; R-070 "signal, not a job", R-071 "kept
apart from jobs"): news, a talk or a funding round that says a company may hire soon. A list of its
own, never joined to jobs. Public contract-award signals get their own table with their reader.
"""

from alembic import op

revision = "0120"
down_revision = "0119"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE hiring_signals (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  company text NOT NULL CHECK (length(company) BETWEEN 1 AND 200),
  summary text NOT NULL CHECK (length(summary) BETWEEN 1 AND 500),
  source_url text CHECK (length(source_url) <= 500),
  happened_on date,
  created_at timestamptz NOT NULL DEFAULT now()
);
-- The person's list, newest first.
CREATE INDEX hiring_signals_person_idx
  ON hiring_signals (workspace_id, user_id, created_at DESC, id DESC);

ALTER TABLE hiring_signals ENABLE ROW LEVEL SECURITY;
ALTER TABLE hiring_signals FORCE ROW LEVEL SECURITY;
CREATE POLICY hiring_signals_self ON hiring_signals
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON hiring_signals TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
