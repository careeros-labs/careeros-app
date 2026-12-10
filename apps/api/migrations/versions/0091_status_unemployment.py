"""The OPT start date and an optional count typed from the person's DSO, for the days-without-work
counter. Sealed with the person's own key, stored only with their OK, private to them. The count
itself is worked out on read, never stored.
"""

from alembic import op

revision = "0091"
down_revision = "0090"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE status_unemployment (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  opt_start_enc bytea NOT NULL,
  sevis_enc bytea,
  confirmed_at timestamptz NOT NULL DEFAULT now(),
  version integer NOT NULL DEFAULT 1 CHECK (version > 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (workspace_id, user_id)
);

ALTER TABLE status_unemployment ENABLE ROW LEVEL SECURITY;
ALTER TABLE status_unemployment FORCE ROW LEVEL SECURITY;
CREATE POLICY status_unemployment_self ON status_unemployment
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON status_unemployment TO careeros_app;
GRANT UPDATE (opt_start_enc, sevis_enc, confirmed_at, version) ON status_unemployment
  TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
