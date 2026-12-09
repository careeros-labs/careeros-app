"""Sign in with Google: find the account an outside identity is already linked to.

auth_identities (0002) already holds (user, provider, subject). Before sign-in the app cannot read
it, so this SECURITY DEFINER function answers one question: which sign-in address does the account
linked to this Google subject have? The app checks that address against the invite list, so a
person whose Google address changed still reaches their own account.
"""

from alembic import op

revision = "0031"
down_revision = "0019"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

CREATE FUNCTION identity_account_email(p_provider text, p_subject text)
RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT u.email FROM auth_identities i JOIN users u ON u.id = i.user_id
   WHERE i.provider = p_provider AND i.subject = p_subject AND u.deleted_at IS NULL
$$;

REVOKE ALL ON FUNCTION identity_account_email(text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION identity_account_email(text, text) TO careeros_app;
-- Postgres requires the new owner to hold CREATE on the schema; it keeps it only for the hand-over.
GRANT CREATE ON SCHEMA public TO careeros_auth;
ALTER FUNCTION identity_account_email(text, text) OWNER TO careeros_auth;
REVOKE CREATE ON SCHEMA public FROM careeros_auth;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
