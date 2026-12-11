"""Careers-site pages that held no job when read (a team page, a search page, a closed job).

Such a page is never stored as a job, so without this list it stays "new" and takes one of the
20 places of every read; with enough of them the real job pages behind them are never read.
A page here is skipped until it is a month old, then read again in case it holds a job by then.
Public board data, only careeros_ingest reads and writes it; rows go with their board.
"""

from alembic import op

revision = "0080"
down_revision = "0168"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE TABLE board_pages_without_job (
  board_id uuid NOT NULL REFERENCES boards ON DELETE CASCADE,
  url text NOT NULL CHECK (length(url) <= 2048),
  checked_at timestamptz NOT NULL,
  PRIMARY KEY (board_id, url)
);

ALTER TABLE board_pages_without_job ENABLE ROW LEVEL SECURITY;
ALTER TABLE board_pages_without_job FORCE ROW LEVEL SECURITY;
CREATE POLICY ingest_all ON board_pages_without_job TO careeros_ingest
  USING (true) WITH CHECK (true);
GRANT SELECT, INSERT, UPDATE, DELETE ON board_pages_without_job TO careeros_ingest;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
