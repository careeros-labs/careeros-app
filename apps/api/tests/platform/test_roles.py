"""The live roles, owners, grants and policies match platform/db/roles.py."""

import psycopg
import pytest

from careeros_api.platform.db.roles import (
    APP_UPDATABLE_USER_COLUMNS,
    LOGIN_ROLES,
    NOLOGIN_ROLES,
    OWNER_ROLE,
    TABLE_GRANTS,
)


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
            "WHERE grantee LIKE 'careeros%%' AND grantee <> %s AND table_schema = 'public'",
            (OWNER_ROLE,),
        ).fetchall()
    live: dict[str, dict[str, set[str]]] = {}
    for grantee, table, privilege in rows:
        live.setdefault(grantee, {}).setdefault(table, set()).add(privilege)
    assert live == {
        role: {t: set(p) for t, p in tables.items()} for role, tables in TABLE_GRANTS.items()
    }


def test_nfr_09_app_may_update_only_harmless_user_columns(admin_db: str) -> None:
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = 'users' "
            "AND has_column_privilege('careeros_app', 'users', column_name, 'UPDATE')"
        ).fetchall()
    assert {r[0] for r in rows} == APP_UPDATABLE_USER_COLUMNS


def test_co_adm_01_email_is_unique_ignoring_case(admin_db: str) -> None:
    with psycopg.connect(admin_db) as conn, pytest.raises(psycopg.errors.UniqueViolation):
        conn.execute("INSERT INTO users (email) VALUES ('RAVI@example.com')")
