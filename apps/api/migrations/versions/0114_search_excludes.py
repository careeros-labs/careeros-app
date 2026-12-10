"""The person's saved search exclude list (CO-SRCH-05): companies (agencies too) and words they
never want to see. One row per entry; search reads them as the search language's exclusions.
"""

from alembic import op

revision = "0114"
down_revision = "0112"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE search_excludes (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('company', 'keyword')),
  value text NOT NULL CHECK (length(value) BETWEEN 1 AND 200),
  created_at timestamptz NOT NULL DEFAULT now()
);
-- The same company or word, in any capitals, is one entry.
CREATE UNIQUE INDEX search_excludes_value_idx
  ON search_excludes (workspace_id, user_id, kind, lower(value));

ALTER TABLE search_excludes ENABLE ROW LEVEL SECURITY;
ALTER TABLE search_excludes FORCE ROW LEVEL SECURITY;
CREATE POLICY search_excludes_self ON search_excludes
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON search_excludes TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
