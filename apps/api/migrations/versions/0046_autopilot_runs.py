"""Supervised autopilot: each person's settings, and one run per job they may apply to.

A run never submits anything: CareerOS prepares it and the person applies and marks it. One run
per job per person, ever, so a job that may already have reached the employer is never prepared
again on its own. Settings have no defaults here; the API's settings model holds them.
"""

from alembic import op

revision = "0046"
down_revision = "0019"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE autopilot_settings (
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  mode text NOT NULL CHECK (mode IN ('off', 'careful')),
  daily_cap int NOT NULL CHECK (daily_cap BETWEEN 1 AND 20),
  company_cap int NOT NULL CHECK (company_cap BETWEEN 1 AND 20),
  max_age_days int NOT NULL CHECK (max_age_days BETWEEN 1 AND 60),
  min_fit text NOT NULL CHECK (min_fit IN ('good', 'excellent')),
  tax_terms text[] NOT NULL CHECK (tax_terms <@ ARRAY['w2', 'c2c', '1099']),
  pause_until date,
  updated_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (workspace_id, user_id)
);

CREATE TABLE autopilot_runs (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  job_id uuid NOT NULL REFERENCES jobs,
  state text NOT NULL CHECK (state IN (
    'queued', 'needs_you', 'ready_for_you', 'submitted', 'failed', 'skipped')),
  reason text NOT NULL CHECK (length(reason) BETWEEN 1 AND 600),
  prepare_key uuid NOT NULL,
  version int NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (workspace_id, user_id, job_id)
);
CREATE INDEX autopilot_runs_list_idx
  ON autopilot_runs (workspace_id, user_id, created_at DESC, id DESC);
CREATE INDEX autopilot_runs_key_idx ON autopilot_runs (workspace_id, user_id, prepare_key);

ALTER TABLE autopilot_settings ENABLE ROW LEVEL SECURITY;
ALTER TABLE autopilot_settings FORCE ROW LEVEL SECURITY;
ALTER TABLE autopilot_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE autopilot_runs FORCE ROW LEVEL SECURITY;
CREATE POLICY autopilot_settings_ws ON autopilot_settings
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));
CREATE POLICY autopilot_runs_ws ON autopilot_runs
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT ON autopilot_settings, autopilot_runs TO careeros_app;
GRANT UPDATE (mode, daily_cap, company_cap, max_age_days, min_fit, tax_terms, pause_until,
              updated_at) ON autopilot_settings TO careeros_app;
GRANT UPDATE (state, reason, version, updated_at) ON autopilot_runs TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
