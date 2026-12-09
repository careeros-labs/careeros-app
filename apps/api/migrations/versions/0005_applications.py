"""The application tracker: one application per job per workspace, and a timeline of its changes.

The book keys applications on a requisition (one opening, several postings). Until requisitions
exist, the key is the job; moving to requisition_id later is an expand-then-contract migration.
"""

from alembic import op

revision = "0005"
down_revision = "0004"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE applications (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  job_id uuid NOT NULL REFERENCES jobs,
  stage text NOT NULL DEFAULT 'saved' CHECK (stage IN (
    'saved', 'applied', 'submitted_by_vendor', 'screening', 'assessment', 'interview',
    'offer', 'negotiating', 'accepted', 'rejected', 'withdrawn', 'ghosted')),
  stage_changed_at timestamptz NOT NULL DEFAULT now(),
  applied_at timestamptz,
  version int NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (workspace_id, job_id)
);
CREATE INDEX applications_list_idx ON applications (workspace_id, stage_changed_at DESC, id DESC);

CREATE TABLE application_events (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  application_id uuid NOT NULL REFERENCES applications ON DELETE CASCADE,
  at timestamptz NOT NULL DEFAULT now(),
  actor text NOT NULL CHECK (actor IN ('user', 'system', 'support') OR actor LIKE 'agent:%'),
  from_stage text,
  to_stage text NOT NULL
);
CREATE INDEX application_events_app_idx ON application_events (application_id, at);

ALTER TABLE applications ENABLE ROW LEVEL SECURITY;
ALTER TABLE applications FORCE ROW LEVEL SECURITY;
ALTER TABLE application_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE application_events FORCE ROW LEVEL SECURITY;
CREATE POLICY applications_ws ON applications
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));
CREATE POLICY application_events_ws ON application_events
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT ON applications, application_events TO careeros_app;
GRANT UPDATE (stage, stage_changed_at, applied_at, version) ON applications TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
