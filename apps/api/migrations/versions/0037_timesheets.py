"""Weekly timesheets per contract: hours, when they were submitted, and when they were approved.

The status and the working days a submitted week has waited are worked out on read, never stored.
"""

from alembic import op

revision = "0037"
down_revision = "0036"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE timesheets (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  contract_id uuid NOT NULL,
  week_start date NOT NULL CHECK (extract(isodow FROM week_start) = 1),
  hours numeric(5, 2) NOT NULL CHECK (hours BETWEEN 0 AND 168),
  submitted_on date,
  approved_on date,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (approved_on IS NULL OR (submitted_on IS NOT NULL AND approved_on >= submitted_on)),
  UNIQUE (contract_id, week_start),
  FOREIGN KEY (contract_id, workspace_id) REFERENCES contracts (id, workspace_id)
    ON DELETE CASCADE
);

ALTER TABLE timesheets ENABLE ROW LEVEL SECURITY;
ALTER TABLE timesheets FORCE ROW LEVEL SECURITY;
CREATE POLICY timesheets_ws ON timesheets
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON timesheets TO careeros_app;
GRANT UPDATE (hours, submitted_on, approved_on) ON timesheets TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
