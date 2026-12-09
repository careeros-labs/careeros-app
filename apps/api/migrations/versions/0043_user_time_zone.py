"""Each person's own time zone (an IANA name such as America/Chicago), so "today" is their today.

NULL means not set yet; the app then counts days in UTC. The app may change only this column on
the person's own row (the users_self policy already limits every UPDATE to their own row).
"""

from alembic import op

revision = "0043"
down_revision = "0070"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE users ADD COLUMN time_zone text
  CONSTRAINT users_time_zone_length CHECK (char_length(time_zone) BETWEEN 1 AND 64);
GRANT UPDATE (time_zone) ON users TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
