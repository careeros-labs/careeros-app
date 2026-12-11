"""Apply runs remember the Idempotency-Key of the call that started them and of the call that
said "submitted", so a repeated click gives the first answer (CO-API-04). A key is a plain uuid
kept with its run; the API only honours it for 24 hours. The app role may set submit_key once,
with the state change; start_key is written on insert.
"""

from alembic import op

revision = "0208"
down_revision = "0207"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE apply_runs ADD COLUMN start_key uuid, ADD COLUMN submit_key uuid;
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX apply_runs_start_key_idx ON apply_runs (user_id, start_key)
  WHERE start_key IS NOT NULL;
-- squawk-ignore require-concurrent-index-creation
CREATE UNIQUE INDEX apply_runs_submit_key_idx ON apply_runs (user_id, submit_key)
  WHERE submit_key IS NOT NULL;
GRANT UPDATE (submit_key) ON apply_runs TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
