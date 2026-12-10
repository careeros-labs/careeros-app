"""When each public signal source is read next (plan row C14): the queue forgets a finished
task, so a once-a-day read keeps its own next time. One row today, for usaspending.gov.
"""

from alembic import op

revision = "0123"
down_revision = "0122"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE signal_sources (
  name text PRIMARY KEY CHECK (length(name) BETWEEN 1 AND 50),
  next_read_at timestamptz NOT NULL DEFAULT now(),
  last_ok_at timestamptz,
  last_error text CHECK (length(last_error) <= 100)
);
INSERT INTO signal_sources (name) VALUES ('usaspending');

ALTER TABLE signal_sources ENABLE ROW LEVEL SECURITY;
ALTER TABLE signal_sources FORCE ROW LEVEL SECURITY;
CREATE POLICY ingest_all ON signal_sources TO careeros_ingest USING (true) WITH CHECK (true);

GRANT SELECT, UPDATE ON signal_sources TO careeros_ingest;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
