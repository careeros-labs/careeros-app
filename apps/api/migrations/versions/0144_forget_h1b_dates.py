"""The H-1B last work day and I-94 end date are deleted with the work status.

They are `pref.*` profile facts. The restrictive DELETE policy lets the app delete the work status,
the phone and their consents, and answers, and nothing else; it now also allows these two keys, so
removing the work status removes every earlier version of both. Nothing is dropped.
"""

from alembic import op

revision = "0144"
down_revision = "0129"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER POLICY app_forget_work_status ON profile_facts
  USING (key IN ('pref.work_status', 'pref.work_status_consent',
                 'pref.h1b_last_work_day', 'pref.h1b_i94_end',
                 'contact.phone', 'contact.phone_consent')
         OR key LIKE 'answer.%');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
