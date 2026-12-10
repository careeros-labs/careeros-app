"""Each job's description word count, kept by Postgres itself (a generated column), so the job
quality sort reads a number instead of counting the words of every description on every page
(about 2.7 s per 20,000 jobs). Counted like Python's str.split(): runs of white space, none at the
ends. Filled for every existing job by this ALTER; never stale, no content hash changes.
"""

from alembic import op

revision = "0117"
down_revision = "0078"

SQL = r"""
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '120s';

-- A one-time rewrite of jobs under an exclusive lock (about 52k rows: ~8 s locally, maybe 15-30 s
-- on the server); run at a quiet time. Searches and ingest wait meanwhile, nothing is lost.
-- squawk-ignore adding-field-with-default
ALTER TABLE jobs ADD COLUMN description_words integer NOT NULL GENERATED ALWAYS AS (
  CASE WHEN coalesce(raw_text, '') ~ '^\s*$' THEN 0
  ELSE array_length(regexp_split_to_array(regexp_replace(raw_text, '^\s+|\s+$', '', 'g'), '\s+'), 1)
  END
) STORED;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
