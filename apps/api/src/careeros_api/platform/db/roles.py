"""The database role table (architecture book, Data §5) as data. tests/platform/test_roles.py checks
the live server against it, so the doc, infra/db/roles.sql and the database cannot drift apart."""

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
# Table privileges per role, added slice by slice.
TABLE_GRANTS: dict[str, dict[str, frozenset[str]]] = {
    "careeros_app": {
        table: frozenset({"SELECT", "INSERT", "UPDATE", "DELETE"})
        for table in ("workspaces", "users", "memberships")
    },
}
