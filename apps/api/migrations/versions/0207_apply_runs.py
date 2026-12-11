"""Apply runs: the record of one apply attempt for an application.

No driver fills or sends anything yet. A run waits for the person (needs_person) until they say
they submitted it, with optional proof text and link, or cancel it. The app role may change only
the state, the end time and the proof; never the owner, the application or the start. One open run
per application (partial unique index). A run goes with its application (ON DELETE CASCADE), but
an application with a run is not unsaved (the unsave check lists apply_runs).
"""

from alembic import op

revision = "0207"
down_revision = "0187"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE apply_runs (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  application_id uuid NOT NULL,
  job_id uuid NOT NULL REFERENCES jobs,
  state text NOT NULL DEFAULT 'queued'
    CHECK (state IN ('queued', 'filling', 'needs_person', 'submitted', 'failed', 'cancelled')),
  started_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  proof_text text CHECK (length(proof_text) BETWEEN 1 AND 2000),
  proof_url text CHECK (length(proof_url) <= 2000 AND proof_url ~ '^https?://'),
  failure_reason text CHECK (length(failure_reason) <= 500),
  FOREIGN KEY (application_id, workspace_id) REFERENCES applications (id, workspace_id)
    ON DELETE CASCADE
);
CREATE INDEX apply_runs_application_idx ON apply_runs (application_id, started_at DESC);
CREATE UNIQUE INDEX apply_runs_one_open_idx ON apply_runs (application_id)
  WHERE state IN ('queued', 'filling', 'needs_person');

ALTER TABLE apply_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE apply_runs FORCE ROW LEVEL SECURITY;
CREATE POLICY apply_runs_ws ON apply_runs
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));
CREATE POLICY person_only ON apply_runs AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT ON apply_runs TO careeros_app;
GRANT UPDATE (state, finished_at, proof_text, proof_url, failure_reason) ON apply_runs
  TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
