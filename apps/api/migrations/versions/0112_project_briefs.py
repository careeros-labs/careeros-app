"""Project briefs (CO-ROLE-04(b), CO-PORT-03; book architecture/data.md project_briefs): a small
project that would prove a skill the person has not used yet, tracked planned / in progress / done.
The brief text comes from rules/project_briefs.json when read, so only the skill and progress are
kept. Done links the DRAFT story its result became.
"""

from alembic import op

revision = "0112"
down_revision = "0111"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE project_briefs (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  skill text NOT NULL CHECK (length(skill) BETWEEN 1 AND 200),
  status text NOT NULL DEFAULT 'planned' CHECK (status IN ('planned', 'in_progress', 'done')),
  evidence_id uuid REFERENCES evidence ON DELETE SET NULL,
  version integer NOT NULL DEFAULT 1 CHECK (version > 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
-- One brief per skill and person, whatever its capitals.
CREATE UNIQUE INDEX project_briefs_skill_idx
  ON project_briefs (workspace_id, user_id, lower(skill));

ALTER TABLE project_briefs ENABLE ROW LEVEL SECURITY;
ALTER TABLE project_briefs FORCE ROW LEVEL SECURITY;
CREATE POLICY project_briefs_self ON project_briefs
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON project_briefs TO careeros_app;
GRANT UPDATE (status, evidence_id, version, updated_at) ON project_briefs TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
