"""Sign-in never makes a second account for the address of an account being deleted.

A users row with deleted_at set is an account in its deletion grace; its email stays until the
hard delete removes the row. identity_sign_in() (0031) looked up the address only among accounts
not deleted, then inserted a new user and hit users_email_key. Now an address that belongs to a
deleted account answers no row, by magic link and by Google alike; after the hard delete the
address is free and signs up fresh. Every rule from 0031 stays.
Two sign-ins at once for the same address, or the same identity, no longer collide on
users_email_key or auth_identities (provider, subject): the one that loses waits for the other to
commit, then starts again and signs in as it would a moment later (by then the other's rows are
committed and seen). Workspaces and memberships have no key two sign-ins can share.
Only careeros_auth may replace its own functions, so the function is replaced as careeros_auth.
"""

from alembic import op

revision = "0070"
down_revision = "0055"

SQL = """
SET LOCAL lock_timeout = '5s';
SET LOCAL statement_timeout = '60s';

GRANT CREATE ON SCHEMA public TO careeros_auth;
SET LOCAL ROLE careeros_auth;

-- Find or create the user for an outside identity; returns the user and their personal workspace,
-- or no row when the identity or the address belongs to a deleted account, or the address's
-- account already has another identity of this provider.
CREATE OR REPLACE FUNCTION identity_sign_in(p_provider text, p_subject text, p_email text)
RETURNS TABLE (user_id uuid, workspace_id uuid)
LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp AS $$
DECLARE
  v_user uuid;
  v_deleted boolean;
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
    SELECT u.id, u.deleted_at IS NOT NULL INTO v_user, v_deleted
      FROM users u WHERE lower(u.email) = v_email;
    IF v_deleted THEN
      RETURN;
    ELSIF v_user IS NULL THEN
      INSERT INTO users (email) VALUES (v_email) ON CONFLICT ((lower(email))) DO NOTHING
        RETURNING id INTO v_user;
      IF v_user IS NULL THEN
        RETURN QUERY SELECT * FROM identity_sign_in(p_provider, p_subject, p_email);
        RETURN;
      END IF;
    ELSIF EXISTS (SELECT 1 FROM auth_identities i
                   WHERE i.user_id = v_user AND i.provider = p_provider) THEN
      RETURN;
    END IF;
    INSERT INTO auth_identities (user_id, provider, subject, email_at_link)
      VALUES (v_user, p_provider, p_subject, v_email) ON CONFLICT (provider, subject) DO NOTHING;
    IF NOT FOUND THEN
      RETURN QUERY SELECT * FROM identity_sign_in(p_provider, p_subject, p_email);
      RETURN;
    END IF;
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

SET LOCAL ROLE careeros_owner;
REVOKE CREATE ON SCHEMA public FROM careeros_auth;
"""


def upgrade() -> None:
    op.execute(SQL)


def downgrade() -> None:
    raise NotImplementedError("Migrations are forward-only.")
