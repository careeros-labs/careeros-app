"""GET /jobs/{id}/trust through the API: the inputs come from the person's own mail, RTRs and the
public filings; another person's private job is a 404."""

from datetime import UTC, datetime
from uuid import UUID, uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import Person
from tests.network.test_vendors import log_rtr, unique
from tests.sponsors.test_job_sponsor import filed
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.trust.test_vendor_trust_api import fresh

pytestmark = pytest.mark.anyio


def mail_for(admin_db: str, who: Person, job_id: str, email: str, flags: list[str]) -> None:
    provider = uuid7().hex
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO mail_messages (workspace_id, user_id, provider_id, from_address, subject,"
            " received_at, sender_flags) VALUES (%s, %s, %s, %s, 'Java role', %s, %s)",
            (
                who.workspace_id,
                who.user_id,
                provider,
                email,
                datetime(2026, 12, 3, tzinfo=UTC),
                flags,
            ),
        )
        conn.execute(
            "INSERT INTO mail_job_sources (job_id, provider_id, workspace_id, user_id, kind,"
            " sender_name, sender_email, arrived_at) VALUES (%s, %s, %s, %s, 'vendor_requirement',"
            " %s, %s, %s)",
            (
                job_id,
                provider,
                who.workspace_id,
                who.user_id,
                "Priya Sharma",  # a person's name: the vendor is found by the email domain
                email,
                datetime(2026, 12, 3, tzinfo=UTC),
            ),
        )


async def test_co_trust_01_a_mail_job_shows_every_input_with_its_source(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    email, ravi = fresh(admin_db, "Ravi")
    vendor = unique("Apex Staffing")
    marker = await seed(ingest_pool, java_text="Pay the $60 training fee to start.")
    filed(admin_db, f"example health {marker}", {2025: 42})
    try:
        with signed_in_client(email) as client:
            found = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
            job = next(j for j in found if j["title"].startswith("Java"))
            mail_for(
                admin_db,
                ravi,
                job["id"],
                f"priya@{vendor.lower().replace(' ', '')}.example",
                ["lookalike_domain", "reply_to_differs"],
            )
            log_rtr(client, vendor=vendor, title="Java Developer", job_id=job["id"])
            got = client.get(f"/api/v1/jobs/{job['id']}/trust")
    finally:
        # The mail tests count every mail_job_sources row in the shared database.
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "DELETE FROM mail_job_sources WHERE workspace_id = %s", (ravi.workspace_id,)
            )
            conn.execute("DELETE FROM mail_messages WHERE workspace_id = %s", (ravi.workspace_id,))
    assert got.status_code == 200, got.text
    body = got.json()
    by = {i["code"]: i for i in body["inputs"]}
    assert by["posting_signs"]["points"] < 0
    assert by["posting_signs"]["known"]
    assert (by["sender_checks"]["value"], by["sender_checks"]["points"]) == (
        "1 strong sign, 1 weaker sign",
        -28,
    )
    assert by["sender_checks"]["source"] == "Our checks on your job mail of 3 Dec."
    assert by["your_history"]["points"] == 15
    assert (by["h1b_filings"]["value"], by["h1b_filings"]["points"]) == (
        "42 filings in the newest year",
        0,
    )
    assert by["h1b_filings"]["source"].startswith(
        "US Department of Labor, LCA disclosure data, FY2025"
    )
    for code in ("sender_login_checks", "domain_age", "e_verify"):
        assert (by[code]["known"], by[code]["value"], by[code]["points"]) == (False, "not known", 0)
    assert body["rough_estimate"] == 50 + sum(i["points"] for i in body["inputs"])
    assert body["weights_set"] is False


async def test_co_trust_01_a_public_job_has_no_sender_inputs(
    ingest_pool: AsyncConnectionPool, world: object
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
        body = client.get(f"/api/v1/jobs/{job['id']}/trust").json()
    by = {i["code"]: i for i in body["inputs"]}
    assert (by["sender_checks"]["known"], by["your_history"]["known"]) == (False, False)
    assert body["rough_estimate"] <= 50  # the posting's own signs are known


async def test_h7_another_persons_private_job_is_a_404(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    (ravi_email, ravi), (meera_email, _) = fresh(admin_db, "Ravi"), fresh(admin_db, "Meera")
    marker = await seed(ingest_pool)
    with signed_in_client(ravi_email) as client:
        job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE jobs SET owner_workspace_id = %s, captured_by = %s, requisition_id = NULL,"
            " proof_keys = NULL WHERE id = %s",
            (ravi.workspace_id, ravi.user_id, job["id"]),
        )
    with signed_in_client(ravi_email) as client:
        assert client.get(f"/api/v1/jobs/{job['id']}/trust").status_code == 200
    with signed_in_client(meera_email) as client:
        assert client.get(f"/api/v1/jobs/{job['id']}/trust").status_code == 404
        assert client.get(f"/api/v1/jobs/{UUID(int=1)}/trust").status_code == 404


def test_co_trust_01_job_trust_needs_sign_in(admin_db: str) -> None:
    with signed_in_client(fresh(admin_db, "Sam")[0]) as client:
        client.cookies.clear()
        assert client.get(f"/api/v1/jobs/{UUID(int=1)}/trust").status_code == 401
