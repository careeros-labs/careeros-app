"""The live roles, owners, grants and policies match platform/db/roles.py."""

from uuid import uuid7

import psycopg
import pytest

from careeros_api.platform.db.roles import (
    ADMIN_COLUMN_GRANTS,
    ADMIN_ROLE,
    APP_FUNCTIONS,
    APP_UPDATABLE_USER_COLUMNS,
    AUTH_ROLE,
    FENCE_ROLE,
    KEYS_ROLE,
    LIMITS_ROLE,
    LOGIN_ROLES,
    NOLOGIN_ROLES,
    NOTIFY_ROLE,
    OWNER_ROLE,
    QUEUE_FUNCTIONS,
    TABLE_GRANTS,
)
from tests.conftest import as_role


def test_nfr_09_no_careeros_role_is_superuser_or_bypasses_rls(admin_db: str) -> None:
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT rolname, rolsuper, rolbypassrls, rolcanlogin FROM pg_roles "
            "WHERE rolname LIKE 'careeros%'"
        ).fetchall()
    assert not [r[0] for r in rows if r[1] or r[2]]
    assert {r[0] for r in rows if r[3]} == LOGIN_ROLES
    assert {r[0] for r in rows if not r[3]} >= NOLOGIN_ROLES


def test_nfr_09_every_table_is_owned_by_the_nologin_owner_role(admin_db: str) -> None:
    with psycopg.connect(admin_db) as conn:
        owners = conn.execute(
            "SELECT DISTINCT tableowner FROM pg_tables WHERE schemaname = 'public'"
        ).fetchall()
    assert owners == [(OWNER_ROLE,)]


def test_co_fnd_01_every_app_table_forces_rls_and_has_a_policy(admin_db: str) -> None:
    with psycopg.connect(admin_db) as conn:
        bad = conn.execute(
            """SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
               WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relname <> 'alembic_version'
                 AND (NOT c.relrowsecurity OR NOT c.relforcerowsecurity
                      OR NOT EXISTS (SELECT 1 FROM pg_policies p WHERE p.tablename = c.relname))"""
        ).fetchall()
    assert bad == []


def test_nfr_09_table_grants_match_role_table(admin_db: str) -> None:
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT grantee, table_name, privilege_type FROM information_schema.role_table_grants "
            "WHERE grantee LIKE 'careeros%%' AND grantee <> ALL(%s) AND table_schema = 'public'",
            ([OWNER_ROLE, AUTH_ROLE, FENCE_ROLE, NOTIFY_ROLE, KEYS_ROLE, LIMITS_ROLE],),
        ).fetchall()
    live: dict[str, dict[str, set[str]]] = {}
    for grantee, table, privilege in rows:
        live.setdefault(grantee, {}).setdefault(table, set()).add(privilege)
    assert live == {
        role: {t: set(p) for t, p in tables.items()} for role, tables in TABLE_GRANTS.items()
    }


def test_co_adm_04_admin_role_reads_only_the_columns_it_needs(admin_db: str) -> None:
    """careeros_admin's column grants match roles.py; it can never read a task's payload."""
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT table_name, column_name, privilege_type"
            " FROM information_schema.column_privileges"
            " WHERE grantee = %s AND table_schema = 'public' AND table_name = ANY(%s)",
            (ADMIN_ROLE, list(ADMIN_COLUMN_GRANTS)),
        ).fetchall()
        payload = conn.execute(
            "SELECT has_column_privilege(%s, 'tasks', 'payload', 'SELECT')", (ADMIN_ROLE,)
        ).fetchone()
    live: dict[str, dict[str, set[str]]] = {}
    for table, column, privilege in rows:
        live.setdefault(table, {}).setdefault(privilege, set()).add(column)
    assert live == {
        t: {p: set(c) for p, c in grants.items()} for t, grants in ADMIN_COLUMN_GRANTS.items()
    }
    assert payload == (False,)


def test_nfr_09_app_may_update_only_harmless_user_columns(admin_db: str) -> None:
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = 'users' "
            "AND has_column_privilege('careeros_app', 'users', column_name, 'UPDATE')"
        ).fetchall()
    assert {r[0] for r in rows} == APP_UPDATABLE_USER_COLUMNS


def test_co_adm_01_email_is_unique_ignoring_case(admin_db: str) -> None:
    # Its own person, so it passes alone and in any order; rolled back, so nothing stays.
    email = f"sam-{uuid7().hex[-8:]}@example.com"
    with psycopg.connect(admin_db) as conn:
        conn.execute("INSERT INTO users (email) VALUES (%s)", (email,))
        with pytest.raises(psycopg.errors.UniqueViolation):
            conn.execute("INSERT INTO users (email) VALUES (%s)", (email.upper(),))
        conn.rollback()


def test_nfr_09_each_owner_function_runs_for_exactly_one_role(admin_db: str) -> None:
    """The app's functions for the app alone; the scheduler's (every person's IDs) for the queue
    role alone."""
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT p.proname, has_function_privilege('careeros_app', p.oid, 'EXECUTE'),"
            " has_function_privilege('careeros_queue', p.oid, 'EXECUTE'),"
            " pg_get_userbyid(p.proowner)"
            " FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
            " WHERE n.nspname = 'public' AND p.prosecdef"
        ).fetchall()
    assert {r[0]: r[3] for r in rows} == APP_FUNCTIONS | QUEUE_FUNCTIONS
    for name, app, queue, _ in rows:
        assert (app, queue) == ((False, True) if name in QUEUE_FUNCTIONS else (True, False)), name
    with psycopg.connect(admin_db) as conn:
        for role in (AUTH_ROLE, FENCE_ROLE, NOTIFY_ROLE, KEYS_ROLE, LIMITS_ROLE, ADMIN_ROLE):
            kept = conn.execute("SELECT has_schema_privilege(%s, 'public', 'CREATE')", (role,))
            assert kept.fetchone() == (False,), role


def test_nfr_09_login_roles_do_not_inherit_owner_rights(admin_db: str) -> None:
    """The migrator can switch to the owner on purpose, but reads nothing by default."""
    with (
        psycopg.connect(as_role("careeros_migrator")) as conn,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        conn.execute("SELECT count(*) FROM users")
