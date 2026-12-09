"""Passed jobs: a person says a job is not for them, with an optional reason and short note.

One row per person and job. Search and Today hide the job from that person only; the job itself
stays. Undo deletes the row. Each person sees and changes only their own rows.
"""

from alembic import op

revision = "0045"
down_revision = "0019"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE passed_jobs (
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  job_id uuid NOT NULL REFERENCES jobs,
  reason text CHECK (reason IN ('not_my_field', 'too_junior', 'too_senior', 'wrong_place',
                                'pay_too_low', 'no_c2c', 'bad_company', 'other')),
  note text CHECK (length(note) <= 200),
  passed_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (workspace_id, user_id, job_id)
);
CREATE INDEX passed_jobs_when_idx ON passed_jobs (workspace_id, user_id, passed_at, job_id);

ALTER TABLE passed_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE passed_jobs FORCE ROW LEVEL SECURITY;
CREATE POLICY passed_jobs_self ON passed_jobs
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT, DELETE ON passed_jobs TO careeros_app;
GRANT UPDATE (reason, note, passed_at) ON passed_jobs TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
