"""Indexes for the jobs list at a million jobs (book: NFR-01, NFR-03; tools/search_benchmark.py).

jobs_newest_idx serves the list newest first (coalesce(posted_at, first_seen_at), id), so a page and
the capped count read the newest rows and stop instead of sorting every open job: the default list
took about 7 s at a million fake jobs before, 5 ms with it and the capped count. jobs_first_seen_idx
serves "new since your last visit" (first_seen_at after the last visit).

Built CONCURRENTLY, outside the migration's transaction, so reads and ingest go on meanwhile. A
failed build leaves an invalid index behind; each is dropped first, so a rerun builds it again.
"""

from alembic import op

revision = "0127"
down_revision = "0121"  # main's head: 0121_resume_engagements comes after 0126

SQL = """
-- Session settings: the statements below run outside a transaction. CONCURRENTLY waits for running
-- transactions but never blocks reads or writes, and a big table may take minutes to index. Squawk
-- assumes a transaction (.squawk.toml), but upgrade() below runs these outside one.
SET lock_timeout = '5s';
SET statement_timeout = '30min';
-- squawk-ignore ban-concurrent-index-creation-in-transaction
DROP INDEX CONCURRENTLY IF EXISTS jobs_newest_idx;
-- squawk-ignore ban-concurrent-index-creation-in-transaction
CREATE INDEX CONCURRENTLY IF NOT EXISTS jobs_newest_idx
  ON jobs ((coalesce(posted_at, first_seen_at)) DESC, id DESC) WHERE status = 'active';
-- squawk-ignore ban-concurrent-index-creation-in-transaction
DROP INDEX CONCURRENTLY IF EXISTS jobs_first_seen_idx;
-- squawk-ignore ban-concurrent-index-creation-in-transaction
CREATE INDEX CONCURRENTLY IF NOT EXISTS jobs_first_seen_idx
  ON jobs (first_seen_at) WHERE status = 'active';
RESET statement_timeout;
RESET lock_timeout;
"""


def upgrade() -> None:
    # CONCURRENTLY cannot run inside a transaction, nor two to one statement.
    with op.get_context().autocommit_block():
        for statement in SQL.split(";"):
            if statement.strip():
                op.execute(statement)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
