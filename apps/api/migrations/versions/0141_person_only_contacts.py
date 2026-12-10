"""Contacts, calls, promises and referral asks are the person's own, also in a workspace with
several members (as in 0118). Their policies checked only the workspace, so a teammate could read
them.

Each table gets the RESTRICTIVE person_only policy for careeros_app: the row's user is the
signed-in person. It is ANDed with the existing workspace policy. No data changes.
"""

from alembic import op

revision = "0141"
down_revision = "0140"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE POLICY person_only ON contacts AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON contact_applications AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON calls AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON call_applications AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON promises AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
CREATE POLICY person_only ON referral_asks AS RESTRICTIVE FOR ALL TO careeros_app
  USING (user_id = (SELECT app_user_id())) WITH CHECK (user_id = (SELECT app_user_id()));
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
