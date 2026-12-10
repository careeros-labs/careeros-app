"""H-1B filing history per employer, from the US Department of Labor's public LCA disclosure
files: one row per employer (by normalised name) per fiscal year, with counts, top job titles and
worksite states. Only these counts are kept; the files' contact names, emails and lawyers are never
read into the database. One list for everyone, written only by the loader command.
"""

from alembic import op

revision = "0143"
down_revision = "0145"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE employer_lca_years (
  name_key text NOT NULL CHECK (length(name_key) BETWEEN 1 AND 200),
  fiscal_year bigint NOT NULL CHECK (fiscal_year BETWEEN 2000 AND 2100),
  legal_name text NOT NULL CHECK (length(legal_name) BETWEEN 1 AND 300),
  filings bigint NOT NULL CHECK (filings > 0),
  certified bigint NOT NULL CHECK (certified >= 0),
  certified_withdrawn bigint NOT NULL CHECK (certified_withdrawn >= 0),
  withdrawn bigint NOT NULL CHECK (withdrawn >= 0),
  denied bigint NOT NULL CHECK (denied >= 0),
  new_employment bigint NOT NULL CHECK (new_employment >= 0),
  top_titles jsonb NOT NULL,
  states jsonb NOT NULL,
  source_file text NOT NULL CHECK (length(source_file) BETWEEN 1 AND 200),
  as_of date NOT NULL,
  PRIMARY KEY (name_key, fiscal_year)
);
-- Which fiscal years are loaded, and replacing one year: both read by year alone.
CREATE INDEX employer_lca_years_year_idx ON employer_lca_years (fiscal_year);

-- One row per loaded fiscal year: the job page reads its newest years from here, never by
-- scanning the counts.
CREATE TABLE lca_loads (
  fiscal_year bigint PRIMARY KEY CHECK (fiscal_year BETWEEN 2000 AND 2100),
  source_file text NOT NULL CHECK (length(source_file) BETWEEN 1 AND 200),
  as_of date NOT NULL,
  loaded_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE lca_loads ENABLE ROW LEVEL SECURITY;
ALTER TABLE lca_loads FORCE ROW LEVEL SECURITY;
CREATE POLICY ingest_all ON lca_loads TO careeros_ingest USING (true) WITH CHECK (true);
CREATE POLICY app_read ON lca_loads FOR SELECT TO careeros_app USING (true);
GRANT SELECT, INSERT, DELETE ON lca_loads TO careeros_ingest;
GRANT SELECT ON lca_loads TO careeros_app;

ALTER TABLE employer_lca_years ENABLE ROW LEVEL SECURITY;
ALTER TABLE employer_lca_years FORCE ROW LEVEL SECURITY;
CREATE POLICY ingest_all ON employer_lca_years TO careeros_ingest USING (true) WITH CHECK (true);
CREATE POLICY app_read ON employer_lca_years FOR SELECT TO careeros_app USING (true);

GRANT SELECT, INSERT, DELETE ON employer_lca_years TO careeros_ingest;
GRANT SELECT ON employer_lca_years TO careeros_app;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
