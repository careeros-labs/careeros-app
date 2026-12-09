"""The answer bank: the person's own answers to common application questions.

Answers are `answer.*` profile facts, versioned and sealed by the app like contact details, so they
need no new table or grant. The only change: the restrictive DELETE policy, which lets the app
delete the work status, the phone and their consents and nothing else, now also allows answers, so
deleting an answer removes every earlier version of it. Nothing is dropped.
"""

from alembic import op

revision = "0023"
down_revision = "0022"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER POLICY app_forget_work_status ON profile_facts
  USING (key IN ('pref.work_status', 'pref.work_status_consent',
                 'contact.phone', 'contact.phone_consent')
         OR key LIKE 'answer.%');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
