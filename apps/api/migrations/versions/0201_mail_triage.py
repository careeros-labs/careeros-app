"""The verdict on a kept job mail (CO-TRUST-03): the verdict with its reasons and quotes, worked
out by rules when the mail is kept, and whether the person reported it as fine. Older mail has
no verdict (null) and shows none.
"""

from alembic import op

revision = "0201"
down_revision = "0188"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE mail_messages
  ADD COLUMN triage jsonb CHECK (pg_column_size(triage) <= 4096),
  ADD COLUMN triage_fine boolean NOT NULL DEFAULT false;
-- The row's own policies (mail_messages_own, FORCE RLS) already cover the new columns.
GRANT UPDATE (triage_fine) ON mail_messages TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
