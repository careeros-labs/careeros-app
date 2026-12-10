"""A kept mail's sender name and a Done kept in CareerOS (the Inbox, #331).

- from_name: the display name in the From line ("Anita Rao"), saved when the mail is kept; never
  guessed. Mail kept before has none, except a vendor requirement, whose sender name was already
  saved with the job it made (mail_job_sources.sender_name, the same From line): it is copied.
- done_at: when the person marked the mail done in CareerOS. It only hides the mail in the app;
  Gmail stays read-only and nothing is deleted. The app may set and clear it.

mail_messages and mail_job_sources force row security, so the migration role would see no rows:
row security is off for the copy, in this transaction only.
"""

from alembic import op

revision = "0187"
down_revision = "0186"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE mail_messages ADD COLUMN from_name text CHECK (char_length(from_name) <= 120);
ALTER TABLE mail_messages ADD COLUMN done_at timestamptz;
GRANT UPDATE (done_at) ON mail_messages TO careeros_app;

ALTER TABLE mail_messages NO FORCE ROW LEVEL SECURITY;
ALTER TABLE mail_job_sources NO FORCE ROW LEVEL SECURITY;
UPDATE mail_messages m SET from_name = left(s.sender_name, 120)
  FROM mail_job_sources s
 WHERE s.workspace_id = m.workspace_id AND s.user_id = m.user_id
   AND s.provider_id = m.provider_id AND m.from_name IS NULL
   AND nullif(trim(s.sender_name), '') IS NOT NULL;
ALTER TABLE mail_job_sources FORCE ROW LEVEL SECURITY;
ALTER TABLE mail_messages FORCE ROW LEVEL SECURITY;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
