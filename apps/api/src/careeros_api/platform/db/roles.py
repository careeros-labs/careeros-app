"""Database roles and grants. tests/platform/test_roles.py checks the live server against this."""

LOGIN_ROLES = frozenset(
    {
        "careeros_migrator",
        "careeros_app",
        "careeros_queue",
        "careeros_ingest",
        "careeros_relay",
        "careeros_matcher",
    }
)
OWNER_ROLE = "careeros_owner"
# Roles nobody can log in as. Extra ones made by other branches on a shared server do no harm.
NOLOGIN_ROLES = frozenset({OWNER_ROLE})
# Table privileges per role, added slice by slice.
TABLE_GRANTS: dict[str, dict[str, frozenset[str]]] = {
    "careeros_app": {t: frozenset({"SELECT"}) for t in ("workspaces", "users", "memberships")},
}
# The only users columns the app may UPDATE (never role, email, id or age_confirmed_18).
APP_UPDATABLE_USER_COLUMNS = frozenset({"name", "country", "settings", "last_feed_visit_at"})
