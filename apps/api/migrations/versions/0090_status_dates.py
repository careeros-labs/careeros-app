"""Work permit end dates a person chose to store, one per kind (EAD, OPT, STEM OPT).

Immigration dates are sensitive: each date is sealed with the person's own key, is stored only
after their explicit OK, and is never readable by anyone else, not even others in the workspace.
No document numbers are stored. Days left and warnings are worked out on read, never stored.
"""

from alembic import op

revision = "0090"
down_revision = "0046"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE status_dates (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('ead_end', 'opt_end', 'stem_opt_end')),
  ends_on_enc bytea NOT NULL,
  confirmed_at timestamptz NOT NULL DEFAULT now(),
  version integer NOT NULL DEFAULT 1 CHECK (version > 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (workspace_id, user_id, kind)
);

ALTER TABLE status_dates ENABLE ROW LEVEL SECURITY;
ALTER TABLE status_dates FORCE ROW LEVEL SECURITY;
-- Only the person's own dates, in the workspace they have open.
CREATE POLICY status_dates_self ON status_dates
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON status_dates TO careeros_app;
GRANT UPDATE (ends_on_enc, confirmed_at, version) ON status_dates TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
