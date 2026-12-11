"""A resume version can be marked sent ("Did you submit it?" → Yes), and a sent one stays frozen.

sent_is_frozen (0033) was RESTRICTIVE FOR UPDATE with USING (status <> 'sent') and no WITH CHECK,
so Postgres used USING as the check on the new row too: no update could ever set status 'sent'.
Now USING still keeps every row that is already sent from any change (no column, no going back),
and WITH CHECK (true) lets an approved row become sent. Policy only; no data is touched.
"""

from alembic import op

revision = "0194"
down_revision = "0166"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

DROP POLICY sent_is_frozen ON documents;
CREATE POLICY sent_is_frozen ON documents AS RESTRICTIVE FOR UPDATE TO careeros_app
  USING (status <> 'sent') WITH CHECK (true);
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
