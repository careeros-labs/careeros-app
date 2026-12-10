"""Contract files: the person's own contract, work order or RTR file kept on one of their contracts.

The name and the bytes are stored only sealed with the person's data key (`name_enc`, `data_enc`);
the file is never read for text. A file belongs to its own person's contract (the foreign key
names the contract's id, workspace and person, as 0163 does), so a teammate who knows a contract's
id cannot hang a file on it. It goes with its contract (the 30-minute undo of an accept), with the
person and with the workspace. Rows are only added or deleted, never changed.
"""

from alembic import op

revision = "0165"
down_revision = "0163"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE contract_files (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  contract_id uuid NOT NULL,
  kind text NOT NULL CHECK (kind IN (
    'msa', 'work_order', 'extension', 'coi', 'invoice', 'timesheet', 'rtr', 'contract', 'other'
  )),
  label text CHECK (length(label) <= 100),
  name_enc bytea NOT NULL,
  data_enc bytea NOT NULL,
  size_bytes integer NOT NULL CHECK (size_bytes BETWEEN 1 AND 10000000),
  content_type text NOT NULL CHECK (content_type IN (
    'application/pdf',
    'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
  )),
  created_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (contract_id, workspace_id, user_id)
    REFERENCES contracts (id, workspace_id, user_id) ON DELETE CASCADE
);
CREATE INDEX contract_files_newest ON contract_files
  (workspace_id, user_id, contract_id, created_at DESC, id DESC);

ALTER TABLE contract_files ENABLE ROW LEVEL SECURITY;
ALTER TABLE contract_files FORCE ROW LEVEL SECURITY;
CREATE POLICY contract_files_own ON contract_files
  USING (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()) AND user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON contract_files AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));

GRANT SELECT, INSERT, DELETE ON contract_files TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
