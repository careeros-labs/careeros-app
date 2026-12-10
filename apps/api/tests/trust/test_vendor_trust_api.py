"""The vendor trust line through the API: counted only from the person's own mail, jobs and RTRs,
shown on the vendor and in the RTR check, and never a block."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID, uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.trust import rdap
from tests.conftest import Person
from tests.network.test_vendors import log_rtr, unique
from tests.support.client import signed_in_client
from tests.support.jobs import seed

URL = "/api/v1/network/vendors"


def add_mail(admin_db: str, who: Person, sender: str, flags: list[str]) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO mail_messages (workspace_id, user_id, provider_id, from_address, subject,"
            " received_at, sender_flags) VALUES (%s, %s, %s, %s, 'Java role', now(), %s)",
            (who.workspace_id, who.user_id, uuid7().hex, sender, flags),
        )


def fresh(admin_db: str, name: str) -> tuple[str, Person]:
    """A new person with their own workspace, so mail added here never changes Ravi or Meera."""
    email = f"{name.lower()}.{uuid7().hex[-8:]}@example.com"
    with psycopg.connect(admin_db, autocommit=True) as conn:
        user = conn.execute(
            "INSERT INTO users (email, name) VALUES (%s, %s) RETURNING id", (email, name)
        ).fetchone()
        ws = conn.execute(
            "INSERT INTO workspaces (kind, name) VALUES ('personal', %s) RETURNING id", (name,)
        ).fetchone()
        assert user is not None
        assert ws is not None
        conn.execute(
            "INSERT INTO memberships (workspace_id, user_id, role) VALUES (%s, %s, 'owner')",
            (ws[0], user[0]),
        )
    return email, Person(user_id=user[0], workspace_id=ws[0])


@pytest.fixture
def asked(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """A fake registry: every domain is three weeks old. Records the domains asked."""
    domains: list[str] = []

    async def three_weeks_old(domain: str) -> date:
        domains.append(domain)
        return datetime.now(UTC).date() - timedelta(days=21)

    monkeypatch.setattr(rdap, "registered_on", three_weeks_old)
    return domains


@pytest.mark.anyio
async def test_co_trust_01_vendor_trust_from_own_mail_jobs_and_rtrs(
    ingest_pool: AsyncConnectionPool, admin_db: str, asked: list[str]
) -> None:
    (ravi_email, ravi), (_, meera) = fresh(admin_db, "Ravi"), fresh(admin_db, "Meera")
    name = unique("Apex Staffing")
    domain = f"{name.lower().replace(' ', '')}.example"
    marker = await seed(ingest_pool, java_text="Pay the $60 training fee to start.")
    add_mail(admin_db, ravi, f"sam@mail.{domain}", ["reply_to_differs"])
    add_mail(admin_db, ravi, f"lina@{domain}", [])
    add_mail(admin_db, ravi, "apex.recruiter@gmail.com", ["free_mail_claims_company"])
    add_mail(admin_db, meera, f"sam@{domain}", ["lookalike_domain"])
    with signed_in_client(ravi_email) as client:
        found = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        job = next(j for j in found if j["title"].startswith("Java"))
        log_rtr(client, vendor=name, title="Java Developer", job_id=job["id"])
        vendor = next(v for v in client.get(URL).json()["items"] if v["name"] == name)
        trust = client.get(f"{URL}/{vendor['id']}/trust")
        checked = client.post("/api/v1/rtr/check", json={"vendor": name, "title": "SRE"}).json()
    assert trust.status_code == 200, trust.text
    body = trust.json()
    assert body["level"] == "risky"
    assert body["summary"] == (
        "Trust: risky — domain 3 weeks old; 1 scam-shield warning; 1 mail with a sender warning;"
        " you gave them 1 RTR"
    )
    assert (body["domain"], asked[0]) == (domain, domain)
    assert checked["vendor_trust"] == body  # the RTR form sees the same line; it still may log
    assert checked["blocked"] is False


@pytest.mark.anyio
async def test_h7_trust_never_counts_another_workspaces_mail_or_rtrs(
    admin_db: str, asked: list[str]
) -> None:
    (ravi_email, ravi_person), (meera_email, _) = fresh(admin_db, "Ravi"), fresh(admin_db, "Meera")
    name = unique("Blue Vendor")
    domain = f"{name.lower().replace(' ', '')}.example"
    add_mail(admin_db, ravi_person, f"sam@{domain}", ["reply_to_differs"])
    with signed_in_client(ravi_email) as ravi:
        log_rtr(ravi, vendor=name, title="Data Engineer")
        ravis = next(v for v in ravi.get(URL).json()["items"] if v["name"] == name)
    with signed_in_client(meera_email) as meera:
        hers = meera.post(URL, json={"name": name}).json()
        mine = meera.get(f"{URL}/{hers['id']}/trust").json()
        theirs = meera.get(f"{URL}/{ravis['id']}/trust")
    assert theirs.status_code == 404
    assert (mine["level"], mine["domain"], mine["summary"]) == (
        "unknown",
        None,
        "Trust: unknown — domain age unknown",
    )
    assert asked == []  # no domain of hers, so nothing was looked up


@pytest.mark.anyio
async def test_co_trust_01_a_named_address_counts_under_its_own_domain(
    admin_db: str, asked: list[str]
) -> None:
    """ "Sam <sam@x.example>" once split into "x.example>", a second domain tied with x.example."""
    name = unique("Lakeside Talent")
    domain = f"{name.lower().replace(' ', '')}.example"
    email, lina = fresh(admin_db, "Lina")
    add_mail(admin_db, lina, f"Sam <sam@mail.{domain}>", ["reply_to_differs"])
    add_mail(admin_db, lina, f"lina@{domain}", [])
    with signed_in_client(email) as client:
        made = client.post(URL, json={"name": name}).json()
        body = client.get(f"{URL}/{made['id']}/trust").json()
    assert (body["domain"], asked) == (domain, [domain])
    assert "1 mail with a sender warning" in body["summary"]


def test_co_trust_01_vendor_trust_needs_sign_in(admin_db: str) -> None:
    with signed_in_client(fresh(admin_db, "Sam")[0]) as client:
        client.cookies.clear()
        signed_out = client.get(f"{URL}/{UUID(int=1)}/trust")
    assert signed_out.status_code == 401
