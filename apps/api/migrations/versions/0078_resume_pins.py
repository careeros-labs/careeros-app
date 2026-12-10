"""Resume versions: when each tailored document was approved, an approved document's text that
never changes again, and one pinned version per company and per end client.

A tailored resume's text is its resume lines with the accepted changes applied, so once it is
approved its changes are frozen too (before, only a sent document's were). A pin keeps the
normalised company or end client name, so "Acme, Inc." and "ACME" are one pin.
"""

from alembic import op

revision = "0078"
down_revision = "0110"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE documents ADD COLUMN approved_at timestamptz;
GRANT UPDATE (approved_at) ON documents TO careeros_app;

CREATE POLICY approved_is_frozen ON document_changes AS RESTRICTIVE FOR UPDATE TO careeros_app
  USING (EXISTS (SELECT 1 FROM documents d WHERE d.id = document_id AND d.status = 'draft'));

CREATE TABLE resume_pins (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  document_id uuid NOT NULL REFERENCES documents ON DELETE CASCADE,
  pinned_for text NOT NULL CHECK (pinned_for IN ('company', 'end_client')),
  name_key text NOT NULL CHECK (length(name_key) BETWEEN 1 AND 200),
  pinned_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (workspace_id, user_id, pinned_for, name_key)
);
CREATE INDEX resume_pins_document_idx ON resume_pins (document_id);

ALTER TABLE resume_pins ENABLE ROW LEVEL SECURITY;
ALTER TABLE resume_pins FORCE ROW LEVEL SECURITY;
CREATE POLICY resume_pins_self ON resume_pins
  USING (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (user_id = (SELECT app_user_id()) AND workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT, DELETE ON resume_pins TO careeros_app;
GRANT UPDATE (document_id, pinned_at) ON resume_pins TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
