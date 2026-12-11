"""CO-AUTO-04: when a task's level drops by itself, remember when and why on the same row. Two new
nullable columns on autonomy_levels (RLS, the person_only policy and the export already cover the
table); no data is changed. dropped_at also marks which events were already counted.
"""

from alembic import op

revision = "0190"
down_revision = "0189"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE autonomy_levels
  ADD COLUMN dropped_at timestamptz,
  ADD COLUMN dropped_reason text CHECK (char_length(dropped_reason) <= 300);

GRANT UPDATE (dropped_at, dropped_reason) ON autonomy_levels TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
