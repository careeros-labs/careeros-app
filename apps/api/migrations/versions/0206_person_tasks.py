"""A person can ask how their own background task is going.

tasks already holds the person's id. careeros_app could not read it at all; now it may read these
columns only (never the payload or the error text), and only its own rows. Nothing is changed or
copied, so no data is touched.
"""

from alembic import op

revision = "0206"
down_revision = "0187"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

GRANT SELECT (id, kind, state, attempts, max_attempts, user_id, created_at) ON tasks
  TO careeros_app;
CREATE POLICY person_read ON tasks FOR SELECT TO careeros_app
  USING (user_id = (SELECT app_user_id()));
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
