"""status_dates may hold a CPT start and end date (for the CPT months clock). Only the allowed
values of status_dates.kind grow; no data changes. The restrictive DELETE policy on profile_facts
also allows the new work-status detail key (TN or E-3), so withdrawing the status removes it.
"""

from alembic import op

revision = "0198"
down_revision = "0188"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

-- The wider rule replaces the old one in one transaction; every kept row already meets it.
-- status_dates holds a few rows per person; validate in a later migration if it ever grows large.
-- squawk-ignore ban-drop-constraint
ALTER TABLE status_dates DROP CONSTRAINT status_dates_kind_check;
ALTER TABLE status_dates ADD CONSTRAINT status_dates_kind_check CHECK (
  kind IN ('ead_end', 'opt_end', 'stem_opt_end', 'cpt_start', 'cpt_end')
) NOT VALID;
-- squawk-ignore constraint-missing-not-valid
ALTER TABLE status_dates VALIDATE CONSTRAINT status_dates_kind_check;

ALTER POLICY app_forget_work_status ON profile_facts
  USING (key IN ('pref.work_status', 'pref.work_status_consent', 'pref.work_status_detail',
                 'pref.h1b_last_work_day', 'pref.h1b_i94_end',
                 'contact.phone', 'contact.phone_consent')
         OR key LIKE 'answer.%');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
