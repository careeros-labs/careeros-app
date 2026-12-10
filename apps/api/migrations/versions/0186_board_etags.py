"""A board's last ETag, so the next read can ask "changed since?" (If-None-Match) and a board that
did not change answers 304 with no body.

etag_at is the time of the full read that gave the ETag. An ETag older than a day is not sent, so
every board is still read in full at least daily (a reader fix reaches it within a day). Both are
public board data, nullable, and only careeros_ingest writes them (it may update boards already).
"""

from alembic import op

revision = "0186"
down_revision = "0177"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE boards ADD COLUMN etag text;
ALTER TABLE boards ADD COLUMN etag_at timestamptz;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
