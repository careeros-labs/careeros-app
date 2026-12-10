"""The evidence bank: the person's own true stories about their work (book: work/resume.md, "one
evidence bank, many honest versions"; requirements CO-EVD-01/02/03/05). The story is sealed with
the person's own key. Imported items start as drafts (verified false) and only the person's click
confirms them; only confirmed items prove a skill.
"""

from alembic import op

revision = "0094"
down_revision = "0093"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE evidence (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  origin text NOT NULL CHECK (origin IN ('typed', 'resume')),
  verified boolean NOT NULL,
  body_enc bytea NOT NULL,
  source_line integer CHECK (source_line > 0),
  version integer NOT NULL DEFAULT 1 CHECK (version > 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX evidence_user_idx ON evidence (workspace_id, user_id, created_at);

ALTER TABLE evidence ENABLE ROW LEVEL SECURITY;
ALTER TABLE evidence FORCE ROW LEVEL SECURITY;
CREATE POLICY evidence_self ON evidence
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON evidence TO careeros_app;
GRANT UPDATE (body_enc, verified, version, updated_at) ON evidence TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
