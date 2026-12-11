"""Apply lanes (CO-APP-08): one "review before any run" switch per lane, kept with the autopilot
settings. All three default to on; a run in a lane whose switch is on starts only on the person's
"start now". The app role may change them like the other settings columns.
"""

from alembic import op

revision = "0223"
down_revision = "0226"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE autopilot_settings
  ADD COLUMN review_direct boolean NOT NULL DEFAULT true,
  ADD COLUMN review_vendor_submitted boolean NOT NULL DEFAULT true,
  ADD COLUMN review_auto_prepared boolean NOT NULL DEFAULT true;
GRANT UPDATE (review_direct, review_vendor_submitted, review_auto_prepared)
  ON autopilot_settings TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
