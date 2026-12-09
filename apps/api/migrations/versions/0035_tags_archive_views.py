"""Tags, archive and saved views for the tracker.

`applications` gets `tags` (the person's own short labels, such as "referral") and `archived_at`
(put away, not deleted: unarchive brings it back). Both are plain columns added with a constant
default or none, so Postgres changes only the catalog, never the rows.

`application_views` keeps each person's named Applications views: the tab, layout, tag filter,
archived switch, sort and columns, as checked JSON. A view belongs to one person, so its policy
checks the person as well as the workspace. One name per person: saving it again replaces it.

Numbers 0022-0034 belong to other branches: renumber at merge if needed.

Relinked for the d2 wave: down_revision 0057 (was 0021).
"""

from alembic import op

revision = "0035"
down_revision = "0057"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE applications
  ADD COLUMN tags text[] NOT NULL DEFAULT '{}',
  ADD COLUMN archived_at timestamptz;
GRANT UPDATE (tags, archived_at) ON applications TO careeros_app;

CREATE TABLE application_views (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  name text NOT NULL CHECK (length(name) BETWEEN 1 AND 60),
  settings jsonb NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (workspace_id, user_id, name)
);

ALTER TABLE application_views ENABLE ROW LEVEL SECURITY;
ALTER TABLE application_views FORCE ROW LEVEL SECURITY;
CREATE POLICY application_views_own ON application_views
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT, DELETE ON application_views TO careeros_app;
GRANT UPDATE (settings, updated_at) ON application_views TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
