"""A saved job can be unsaved (saving is a reversible write): the app may delete an application,
but only one still in the "saved" stage. The service also locks the row and checks that nothing
else points at it (no event besides its creation, no interview round, offer, contract, receipt,
mail or mail suggestion): receipts and mail suggestions would be deleted with it (ON DELETE
CASCADE) and mail would lose its link. The action log keeps its "job.save" row: it has no
foreign key on purpose.
"""

from alembic import op

revision = "0145"
down_revision = "0144"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

GRANT DELETE ON applications TO careeros_app;
-- Even a bug in the code can never delete a real application.
CREATE POLICY only_saved_deleted ON applications AS RESTRICTIVE FOR DELETE TO careeros_app
  USING (stage = 'saved');
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
