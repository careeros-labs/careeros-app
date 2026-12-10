"""Between an accepted offer and the first approved timesheet: the start steps a person ticked on a
contract (background check, work order, equipment, start date confirmed), and the one switch that
turns the whole start check off.

Both are the person's own, also in a shared workspace (person_only, as in 0118). A tick goes with
its contract (the 30-minute undo of an accept deletes the contract), and both go with the person
or the workspace. A tick is added or removed, never changed, so the app gets no UPDATE. A row in
start_check_off means "off"; no row means on, the default. New tables only, no data changes.
"""

from alembic import op

revision = "0160"
down_revision = "0163"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE contract_start_steps (
  contract_id uuid NOT NULL,
  step text NOT NULL
    CHECK (step IN ('background_check', 'work_order', 'equipment', 'start_confirmed')),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  done_at timestamptz NOT NULL DEFAULT now(),
  -- user_id in the key: a teammate's hidden row must never block the owner's own tick.
  PRIMARY KEY (contract_id, user_id, step),
  -- Foreign keys ignore row-level security: the pair keeps a tick on its own workspace's contract.
  FOREIGN KEY (contract_id, workspace_id) REFERENCES contracts (id, workspace_id)
    ON DELETE CASCADE
);
CREATE INDEX contract_start_steps_person_idx ON contract_start_steps (workspace_id, user_id);

CREATE TABLE start_check_off (
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  off_since timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (workspace_id, user_id)
);

ALTER TABLE contract_start_steps ENABLE ROW LEVEL SECURITY;
ALTER TABLE contract_start_steps FORCE ROW LEVEL SECURITY;
CREATE POLICY contract_start_steps_own ON contract_start_steps TO careeros_app
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON contract_start_steps AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));

ALTER TABLE start_check_off ENABLE ROW LEVEL SECURITY;
ALTER TABLE start_check_off FORCE ROW LEVEL SECURITY;
CREATE POLICY start_check_off_own ON start_check_off TO careeros_app
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON start_check_off AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT, DELETE ON contract_start_steps, start_check_off TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
