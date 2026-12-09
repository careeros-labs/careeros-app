"""The private journal: short dated entries about the search, readable only by their writer.

The text is the person's own words, so it is stored only sealed (`text_enc`, the writer's data
key). The policy limits every row to the signed-in person, not only to the workspace: a shared
workspace never shows one member's journal to another. The app may change only the text and its
time, never the owner or the first date.

Numbered 0055 so it does not clash with numbers other branches use after 0021.

Relinked for the d2 wave: down_revision 0053 (was 0021).
"""

from alembic import op

revision = "0055"
down_revision = "0053"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE journal_entries (
  id uuid PRIMARY KEY,
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  text_enc bytea NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX journal_entries_newest ON journal_entries
  (workspace_id, user_id, created_at DESC, id DESC);

ALTER TABLE journal_entries ENABLE ROW LEVEL SECURITY;
ALTER TABLE journal_entries FORCE ROW LEVEL SECURITY;
CREATE POLICY journal_entries_own ON journal_entries
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT, DELETE ON journal_entries TO careeros_app;
GRANT UPDATE (text_enc, updated_at) ON journal_entries TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
