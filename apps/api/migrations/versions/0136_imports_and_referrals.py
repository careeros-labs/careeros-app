"""LinkedIn Connections import and the referral ledger.

contacts.source may now also be 'linkedin_export' (a contact made from the user's own LinkedIn
data export). The wider check is added NOT VALID here and validated in 0137, its own
transaction; every existing row is 'manual', so it holds.

referral_asks: who the user asked for a referral, to which application or company, when, and
what came of it. The company and the note are sealed in `private_enc` (the data key of the
ask's owner); the dates and the status stay readable for lists and reminders. An ask goes with
its contact; when its application goes, the ask stays without it.
"""

from alembic import op

revision = "0136"
down_revision = "0135"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- Only widens the allowed values; the same name comes back at once in this transaction.
-- squawk-ignore ban-drop-constraint
ALTER TABLE contacts DROP CONSTRAINT contacts_source_check;
ALTER TABLE contacts ADD CONSTRAINT contacts_source_check
  CHECK (source IN ('manual', 'linkedin_export')) NOT VALID;

CREATE TABLE referral_asks (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  workspace_id uuid NOT NULL REFERENCES workspaces ON DELETE CASCADE,
  user_id uuid NOT NULL REFERENCES users ON DELETE CASCADE,
  contact_id uuid NOT NULL,
  application_id uuid,
  asked_on date NOT NULL,
  status text NOT NULL DEFAULT 'asked'
    CHECK (status IN ('asked', 'agreed', 'submitted', 'declined', 'no_answer')),
  thank_you_on date,
  thanked_at timestamptz,
  private_enc bytea NOT NULL,
  version int NOT NULL DEFAULT 1,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  FOREIGN KEY (contact_id, workspace_id) REFERENCES contacts (id, workspace_id) ON DELETE CASCADE,
  FOREIGN KEY (application_id, workspace_id) REFERENCES applications (id, workspace_id)
    ON DELETE SET NULL (application_id)
);
CREATE INDEX referral_asks_list_idx ON referral_asks (workspace_id, asked_on, id);
CREATE INDEX referral_asks_contact_idx ON referral_asks (workspace_id, contact_id);

ALTER TABLE referral_asks ENABLE ROW LEVEL SECURITY;
ALTER TABLE referral_asks FORCE ROW LEVEL SECURITY;
CREATE POLICY referral_asks_ws ON referral_asks
  USING (workspace_id = (SELECT app_workspace_id()))
  WITH CHECK (workspace_id = (SELECT app_workspace_id()));

GRANT SELECT, INSERT ON referral_asks TO careeros_app;
GRANT UPDATE (application_id, status, thank_you_on, thanked_at, private_enc, version, updated_at)
  ON referral_asks TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
