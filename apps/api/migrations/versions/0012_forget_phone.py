"""Removing a phone number deletes every earlier version of it (like withdrawing the work status).

Contact details are `contact.*` profile facts, sealed by the app; they need no new table or grant.
The only change: the restrictive DELETE policy, which let the app delete the two work-status keys
and nothing else, now also allows the phone and its consent. Nothing is dropped.
"""

from alembic import op

revision = "0012"
down_revision = "0011"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- The name stays (a rename is not worth breaking anything); it now covers the phone as well.
ALTER POLICY app_forget_work_status ON profile_facts
  USING (key IN ('pref.work_status', 'pref.work_status_consent',
                 'contact.phone', 'contact.phone_consent'));
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
