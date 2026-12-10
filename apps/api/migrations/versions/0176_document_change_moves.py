"""CO-TLR-01: a tailoring change may move a bullet up within its job (its own words, never
rewritten). moved_from is the line it comes from; line_n is the line it goes above. Null for every
other change. A new nullable column: no data is changed.
"""

from alembic import op

revision = "0176"
down_revision = "0146"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

ALTER TABLE document_changes ADD COLUMN moved_from int CHECK (moved_from > 0);
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
