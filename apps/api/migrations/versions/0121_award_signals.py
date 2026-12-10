"""Public contract-award signals (plan row C14; R-070 "signal, not a job", R-071 "kept apart"):
new US federal awards for IT services, from usaspending.gov. One list for everyone, written only
by the reader, never joined to jobs and never tied to a person.
"""

from alembic import op

revision = "0121"
down_revision = "0120"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE award_signals (
  id uuid PRIMARY KEY DEFAULT uuidv7(),
  -- The source's own id for the award, so reading it again updates the row.
  award_key text NOT NULL UNIQUE CHECK (length(award_key) BETWEEN 1 AND 200),
  company text NOT NULL CHECK (length(company) BETWEEN 1 AND 200),
  summary text NOT NULL CHECK (length(summary) BETWEEN 1 AND 500),
  source_url text NOT NULL CHECK (length(source_url) <= 500),
  amount_usd numeric(15, 2),
  awarded_on date NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
-- The public list, newest award first.
CREATE INDEX award_signals_newest_idx ON award_signals (awarded_on DESC, id DESC);

ALTER TABLE award_signals ENABLE ROW LEVEL SECURITY;
ALTER TABLE award_signals FORCE ROW LEVEL SECURITY;
CREATE POLICY ingest_all ON award_signals TO careeros_ingest USING (true) WITH CHECK (true);
CREATE POLICY app_read ON award_signals FOR SELECT TO careeros_app USING (true);

GRANT SELECT, INSERT, UPDATE ON award_signals TO careeros_ingest;
GRANT SELECT ON award_signals TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
