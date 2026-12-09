"""Sign in with Google: safer linking of outside identities.

auth_identities (0002) already holds (user, provider, subject). This migration:
- adds identity_account_email(): before sign-in the app cannot read auth_identities, so this answers
  which sign-in address the account linked to a subject has; the app checks that address against
  the invite list, so a person whose Google address changed still reaches their own account;
- changes identity_sign_in(): a deleted account is never signed in by its subject, and an address
  match never links a second identity of the same provider (another Google subject for the same
  address is another Google account, for example an address an employer gave to someone new).
  Both answer no row.
Only careeros_auth may replace its own functions, so the functions are made as careeros_auth.
"""

from alembic import op

revision = "0031"
down_revision = "0023"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

GRANT CREATE ON SCHEMA public TO careeros_auth;
SET LOCAL ROLE careeros_auth;

CREATE FUNCTION identity_account_email(p_provider text, p_subject text)
RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp AS $$
  SELECT u.email FROM auth_identities i JOIN users u ON u.id = i.user_id
   WHERE i.provider = p_provider AND i.subject = p_subject AND u.deleted_at IS NULL
$$;

-- Find or create the user for an outside identity; returns the user and their personal workspace,
-- or no row when the identity belongs to a deleted account or the address's account already has
-- another identity of this provider.
CREATE OR REPLACE FUNCTION identity_sign_in(p_provider text, p_subject text, p_email text)
RETURNS TABLE (user_id uuid, workspace_id uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_user uuid;
  v_ws uuid;
  v_email text := lower(trim(p_email));
BEGIN
  SELECT i.user_id INTO v_user FROM auth_identities i JOIN users u ON u.id = i.user_id
   WHERE i.provider = p_provider AND i.subject = p_subject AND u.deleted_at IS NULL;
  IF v_user IS NULL THEN
    IF EXISTS (SELECT 1 FROM auth_identities i
                WHERE i.provider = p_provider AND i.subject = p_subject) THEN
      RETURN;
    END IF;
    SELECT u.id INTO v_user FROM users u WHERE lower(u.email) = v_email AND u.deleted_at IS NULL;
    IF v_user IS NULL THEN
      INSERT INTO users (email) VALUES (v_email) RETURNING id INTO v_user;
    ELSIF EXISTS (SELECT 1 FROM auth_identities i
                   WHERE i.user_id = v_user AND i.provider = p_provider) THEN
      RETURN;
    END IF;
    INSERT INTO auth_identities (user_id, provider, subject, email_at_link)
      VALUES (v_user, p_provider, p_subject, v_email);
  ELSE
    UPDATE auth_identities SET last_used_at = now()
     WHERE provider = p_provider AND subject = p_subject;
  END IF;
  SELECT m.workspace_id INTO v_ws FROM memberships m JOIN workspaces w ON w.id = m.workspace_id
   WHERE m.user_id = v_user AND w.kind = 'personal' AND w.deleted_at IS NULL
   ORDER BY m.created_at LIMIT 1;
  IF v_ws IS NULL THEN  -- e.g. invited into a team first, or the old personal space was deleted
    INSERT INTO workspaces (kind, name) VALUES ('personal', v_email) RETURNING id INTO v_ws;
    INSERT INTO memberships (workspace_id, user_id, role) VALUES (v_ws, v_user, 'owner');
  END IF;
  RETURN QUERY SELECT v_user, v_ws;
END $$;

REVOKE ALL ON FUNCTION identity_account_email(text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION identity_account_email(text, text) TO careeros_app;

SET LOCAL ROLE careeros_owner;
REVOKE CREATE ON SCHEMA public FROM careeros_auth;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
