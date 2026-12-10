# ruff: noqa: E501  (the SQL strings are one statement each, easier to read unbroken)
"""Two people in one workspace: a row is tied to the person's own parent row, and a key that is
the person's own never collides with a teammate's. Row-level security hides a teammate's row, but
a unique key or a foreign key to the parent still sees it, so a hidden row could take a slot."""

from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid7

import psycopg
import pytest

from tests.conftest import as_role


@dataclass
class Team:
    admin_db: str
    ws: UUID
    asha: UUID
    sam: UUID
    parents: dict[str, UUID]


def _insert(conn: psycopg.Connection[Any], sql: str, *params: Any) -> UUID:
    row = conn.execute(sql + " RETURNING id", params).fetchone()
    assert row is not None
    return UUID(str(row[0]))


@pytest.fixture
def team(admin_db: str) -> Team:
    """Asha and Sam in one workspace, with Asha's own parent rows (made past row-level security)."""
    with psycopg.connect(admin_db, autocommit=True) as c:
        ws = _insert(c, "INSERT INTO workspaces (kind, name) VALUES ('personal', 'Team')")
        users = [
            _insert(
                c,
                "INSERT INTO users (email, name) VALUES (%s, %s)",
                f"{n}-{uuid7()}@example.com",
                n,
            )
            for n in ("Asha", "Sam")
        ]
        for u, role in zip(users, ("owner", "member"), strict=True):
            c.execute(
                "INSERT INTO memberships (workspace_id, user_id, role) VALUES (%s, %s, %s)",
                (ws, u, role),
            )
        a = users[0]
        job = _insert(
            c,
            "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json, content_hash,"
            " first_seen_at, last_seen_at)"
            " VALUES ('test', %s, 'https://jobs.example.com/x', 'Java', 't', '{}', '\\x01', now(), now())",
            str(uuid7()),
        )
        who = (ws, a)
        p = {"job": job}
        p["application"] = _insert(
            c,
            "INSERT INTO applications (workspace_id, user_id, job_id) VALUES (%s, %s, %s)",
            *who,
            job,
        )
        p["contact"] = _insert(
            c,
            "INSERT INTO contacts (workspace_id, user_id, role, private_enc) VALUES (%s, %s, 'recruiter', '\\x01')",
            *who,
        )
        p["call"] = _insert(
            c,
            "INSERT INTO calls (workspace_id, user_id, contact_id, called_at, private_enc) VALUES (%s, %s, %s, now(), '\\x01')",
            *who,
            p["contact"],
        )
        p["offer"] = _insert(
            c,
            "INSERT INTO offers (workspace_id, user_id, rate_amount, tax_term, assumptions_snapshot) VALUES (%s, %s, 80, 'c2c', '{}')",
            *who,
        )
        p["contract"] = _insert(
            c,
            "INSERT INTO contracts (workspace_id, user_id, rate_history) VALUES (%s, %s, '[]')",
            *who,
        )
        p["resume"] = _insert(
            c,
            "INSERT INTO resumes (workspace_id, user_id, filename, content_type, size_bytes, sha256, line_count, body_enc, text_enc) VALUES (%s, %s, 'a.pdf', 'application/pdf', 1, '\\x01', 1, '\\x01', '\\x01')",
            *who,
        )
        p["document"] = _insert(
            c,
            "INSERT INTO documents (workspace_id, user_id, job_id, resume_id, kind, fact_check, lines_enc, prompt_version) VALUES (%s, %s, %s, %s, 'resume', 'passed', '\\x01', 'v1')",
            *who,
            job,
            p["resume"],
        )
        p["mail"] = _insert(
            c,
            "INSERT INTO mail_messages (workspace_id, user_id, provider_id, from_address, subject, received_at) VALUES (%s, %s, 'gm-1', 'a@example.com', 's', now())",
            *who,
        )
    return Team(admin_db, ws, a, users[1], p)


def _as_app(team: Team, user: UUID) -> psycopg.Connection[Any]:
    conn = psycopg.connect(as_role("careeros_app"), autocommit=True)
    conn.execute(
        "SELECT set_config('app.user_id', %s, false), set_config('app.workspace_id', %s, false)",
        (str(user), str(team.ws)),
    )
    return conn


def _hold(team: Team, user: UUID, sql: str, *params: Any) -> None:
    with _as_app(team, user) as conn:
        conn.execute(sql, (team.ws, user, *params))


# Each case: a row for the person pointing at Asha's parent row(s).
CHILDREN: dict[str, tuple[str, tuple[str, ...]]] = {
    "timesheets": (
        "INSERT INTO timesheets (workspace_id, user_id, contract_id, week_start, hours) VALUES (%s, %s, %s, '2026-01-05', 8)",
        ("contract",),
    ),
    "contract_files": (
        "INSERT INTO contract_files (workspace_id, user_id, contract_id, kind, name_enc, data_enc, size_bytes, content_type) VALUES (%s, %s, %s, 'contract', '\\x01', '\\x01', 1, 'application/pdf')",
        ("contract",),
    ),
    "invoices": (
        "INSERT INTO invoices (workspace_id, user_id, contract_id, number, period_start, period_end, amount) VALUES (%s, %s, %s, '1', '2026-01-01', '2026-01-31', 100)",
        ("contract",),
    ),
    "interview_rounds": (
        "INSERT INTO interview_rounds (workspace_id, user_id, application_id, round_type, starts_at, other_tz, private_enc) VALUES (%s, %s, %s, 'vendor_screen', '2026-02-02 10:00+00', 'UTC', '\\x01')",
        ("application",),
    ),
    "application_receipts": (
        "INSERT INTO application_receipts (workspace_id, user_id, application_id, kind, content_type, size_bytes, mac, body, sealed) VALUES (%s, %s, %s, 'file', 'text/plain', 1, '\\x01', '\\x01', true)",
        ("application",),
    ),
    "call_applications": (
        "INSERT INTO call_applications (workspace_id, user_id, call_id, application_id) VALUES (%s, %s, %s, %s)",
        ("call", "application"),
    ),
    "contact_applications": (
        "INSERT INTO contact_applications (workspace_id, user_id, contact_id, application_id) VALUES (%s, %s, %s, %s)",
        ("contact", "application"),
    ),
    "mail_suggestions": (
        "INSERT INTO mail_suggestions (workspace_id, user_id, mail_id, kind, application_id, proposed_stage) VALUES (%s, %s, %s, 'stage', %s, 'interview')",
        ("mail", "application"),
    ),
    "contracts_offer": (
        "INSERT INTO contracts (workspace_id, user_id, rate_history, offer_id) VALUES (%s, %s, '[]', %s)",
        ("offer",),
    ),
    "document_changes": (
        "INSERT INTO document_changes (workspace_id, user_id, document_id, position, line_n, reason_enc, proof_lines) VALUES (%s, %s, %s, 0, 0, '\\x01', ARRAY[1])",
        ("document",),
    ),
    "resume_engagements": (
        "INSERT INTO resume_engagements (workspace_id, user_id, resume_id, line, fields_enc) VALUES (%s, %s, %s, 1, '\\x01')",
        ("resume",),
    ),
}


@pytest.mark.parametrize("table", CHILDREN)
def test_a_teammate_cannot_take_a_slot_under_your_parent_row(team: Team, table: str) -> None:
    sql, parents = CHILDREN[table]
    ids = [team.parents[k] for k in parents]
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        _hold(team, team.sam, sql, *ids)
    _hold(team, team.asha, sql, *ids)


def test_co_ctr_03_a_teammate_cannot_read_or_delete_your_contract_files(team: Team) -> None:
    sql, _ = CHILDREN["contract_files"]
    _hold(team, team.asha, sql, team.parents["contract"])
    with _as_app(team, team.sam) as conn:
        seen = conn.execute("SELECT count(*) FROM contract_files").fetchone()
        gone = conn.execute("DELETE FROM contract_files").rowcount
    with _as_app(team, team.asha) as conn:
        kept = conn.execute("SELECT count(*) FROM contract_files").fetchone()
    assert (seen, gone, kept) == ((0,), 0, (1,))


def test_a_teammate_may_use_the_same_rtr_key(team: Team) -> None:
    key = uuid7()
    sql = (
        "INSERT INTO rtr_records (workspace_id, user_id, idempotency_key, request_mac, vendor,"
        " vendor_key, end_client_key, title, signed_at, expires_on)"
        " VALUES (%s, %s, %s, '\\x01', 'Apex', 'apex', 'x', 'SRE', now(), '2027-01-01')"
    )
    _hold(team, team.sam, sql, key)
    _hold(team, team.asha, sql, key)


def test_a_teammate_may_hold_the_same_mail_id_from_the_provider(team: Team) -> None:
    sql = (
        "INSERT INTO mail_messages (workspace_id, user_id, provider_id, from_address, subject,"
        " received_at) VALUES (%s, %s, 'gm-2', 'a@example.com', 's', now())"
    )
    _hold(team, team.sam, sql)
    _hold(team, team.asha, sql)


def test_the_migration_stops_on_an_existing_row_under_another_persons_parent(admin_db: str) -> None:
    """The migration role sees no rows under FORCE row security, so the check must switch it off."""
    from alembic import command
    from alembic.config import Config
    from psycopg import sql
    from psycopg.conninfo import make_conninfo

    from tests.conftest import ADMIN_URL, API_DIR, TEST_DB

    db = f"{TEST_DB}_mig"
    cfg = Config(str(API_DIR / "alembic.ini"))
    with psycopg.connect(ADMIN_URL, autocommit=True) as c:
        c.execute(sql.SQL("CREATE DATABASE {} OWNER careeros_owner").format(sql.Identifier(db)))
    try:
        import os

        os.environ["CAREEROS_MIGRATE_DATABASE_URL"] = make_conninfo(
            ADMIN_URL, user="careeros_migrator", password="", dbname=db
        )
        from careeros_api.settings import get_settings

        get_settings.cache_clear()
        command.upgrade(cfg, "0143")
        url = make_conninfo(ADMIN_URL, dbname=db)
        forced = "SELECT relname FROM pg_class WHERE relforcerowsecurity ORDER BY 1"
        with psycopg.connect(url, autocommit=True) as c:
            before = c.execute(forced).fetchall()
            ws = _insert(c, "INSERT INTO workspaces (kind, name) VALUES ('personal', 'T')")
            a, b = (
                _insert(c, "INSERT INTO users (email, name) VALUES (%s, 'x')", f"{n}@example.com")
                for n in ("a", "b")
            )
            contract = _insert(
                c,
                "INSERT INTO contracts (workspace_id, user_id, rate_history) VALUES (%s, %s, '[]')",
                ws,
                a,
            )
            c.execute(
                "INSERT INTO timesheets (workspace_id, user_id, contract_id, week_start, hours)"
                " VALUES (%s, %s, %s, '2026-01-05', 8)",
                (ws, b, contract),
            )
        # Up to the migration under test: later ones may add tables of their own with FORCE.
        with pytest.raises(Exception, match="point at another person"):
            command.upgrade(cfg, "0163")
        with psycopg.connect(url, autocommit=True) as c:
            c.execute("DELETE FROM timesheets")
        command.upgrade(cfg, "0163")
        with psycopg.connect(url, autocommit=True) as c:
            assert c.execute(forced).fetchall() == before
    finally:
        os.environ["CAREEROS_MIGRATE_DATABASE_URL"] = make_conninfo(
            ADMIN_URL, user="careeros_migrator", password="", dbname=TEST_DB
        )
        get_settings.cache_clear()
        with psycopg.connect(ADMIN_URL, autocommit=True) as c:
            c.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(db)))
