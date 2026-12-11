"""An RTR can point at the vendor mail it was logged from.

Nullable and set only when the RTR is made (the app role has no UPDATE on it, like the rest of the
signed part), so the proof file can carry the vendor's mail. If the mail is deleted the link goes
back to null and the RTR stays. Row-level security on rtr_records already covers the column.
"""

from alembic import op

revision = "0205"
down_revision = "0191"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE rtr_records ADD COLUMN mail_message_id uuid;
ALTER TABLE rtr_records ADD CONSTRAINT rtr_records_mail_message_id_fkey
  FOREIGN KEY (mail_message_id) REFERENCES mail_messages ON DELETE SET NULL NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE rtr_records VALIDATE CONSTRAINT rtr_records_mail_message_id_fkey;
-- A few RTRs per person: built inside the transaction like the other small indexes.
-- squawk-ignore require-concurrent-index-creation
CREATE INDEX rtr_records_mail_idx ON rtr_records (mail_message_id)
  WHERE mail_message_id IS NOT NULL;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
