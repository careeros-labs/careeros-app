"""Non-solicit radar: a job that names the client of one of the person's own contracts with a
non-solicit marked "in the contract" carries a calm note on its detail. Never a block, never a
length we did not read, never another person's contract."""

from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.main import create_app
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio


def someone(name: str) -> str:
    return f"{name}-{uuid7().hex[-10:]}@example.com"


def contract(
    client: TestClient,
    end_client: str,
    non_solicit: str = "in_contract",
    start: date = date(2025, 3, 3),
    **offer: Any,
) -> Any:
    made_offer = client.post(
        "/api/v1/offers",
        json={
            "tax_term": "c2c",
            "rate_amount": "85",
            "end_client": end_client,
            "vendor_chain": ["Apex Staffing", "Blue Talent"],
        }
        | offer,
    ).json()
    made = client.post(
        f"/api/v1/offers/{made_offer['id']}/accept",
        json={
            "start_date": start.isoformat(),
            "end_date": (start + timedelta(days=365)).isoformat(),
        },
        headers={"Idempotency-Key": str(uuid7())},
    )
    assert made.status_code == 201, made.text
    marked = client.patch(
        f"/api/v1/contracts/{made.json()['id']}/terms", json={"items": {"non_solicit": non_solicit}}
    )
    assert marked.status_code == 200, marked.text
    return made.json()


def job_id(client: TestClient, marker: str, title: str) -> str:
    found = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
    return str(next(j["id"] for j in found if j["title"].startswith(title)))


def notes(client: TestClient, marker: str, title: str) -> Any:
    detail = client.get(f"/api/v1/jobs/{job_id(client, marker, title)}")
    assert detail.status_code == 200, detail.text
    return detail.json()["non_solicit"]


async def test_co_ofr_05_a_job_at_the_client_shows_both_names_and_the_vendor(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(someone("lina")) as client:
        mine = contract(client, f"Example Health {marker}, Inc.")
        at_employer = notes(client, marker, "React Engineer")
    assert at_employer == [
        {
            "contract_id": mine["id"],
            "contract_client": f"Example Health {marker}, Inc.",
            "job_client": f"Example Health {marker}",
            "vendor": "Apex Staffing",
        }
    ]


async def test_co_ofr_05_the_stated_end_client_counts_too(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    bank = f"Example Bank {uuid7().hex[-8:]}"
    marker = await seed(ingest_pool, java_text=f"End client: {bank}. Spring Boot.")
    with signed_in_client(someone("priya")) as client:
        mine = contract(client, bank.upper())
        on_java = notes(client, marker, "Java Developer")
        on_react = notes(client, marker, "React Engineer")
    assert [(n["contract_id"], n["job_client"]) for n in on_java] == [(mine["id"], bank)]
    assert on_react == []


@pytest.mark.parametrize("state", ["unchecked", "not_in_contract", "ask"])
async def test_co_ofr_05_no_note_without_a_recorded_non_solicit(
    ingest_pool: AsyncConnectionPool, world: World, state: str
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(someone("arjun")) as client:
        contract(client, f"Example Health {marker}", non_solicit=state)
        assert notes(client, marker, "React Engineer") == []


async def test_co_ofr_05_another_client_or_a_near_miss_name_shows_nothing(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(someone("sam")) as client:
        contract(client, "Example Bank")
        contract(client, "Example Health")  # only part of "Example Health <marker>"
        contract(client, f"Example Health {marker} Labs")
        assert notes(client, marker, "React Engineer") == []


async def test_co_ofr_05_a_contract_that_has_not_started_shows_nothing(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    later = datetime.now(UTC).date() + timedelta(days=30)  # relative: never turns into the past
    with signed_in_client(someone("meera")) as client:
        contract(client, f"Example Health {marker}", start=later)
        assert notes(client, marker, "React Engineer") == []


async def test_co_ofr_05_the_job_the_contract_came_from_shows_nothing(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(someone("ravi")) as client:
        own = job_id(client, marker, "React Engineer")
        app = client.post("/api/v1/applications", json={"job_id": own})
        assert app.status_code == 201, app.text
        mine = contract(client, f"Example Health {marker}", application_id=app.json()["id"])
        on_own = notes(client, marker, "React Engineer")
        on_other = notes(client, marker, "Data Analyst")
    assert on_own == []
    assert [n["contract_id"] for n in on_other] == [mine["id"]]


async def test_h7_a_teammates_contract_never_shows(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    asha, sam = someone("asha"), someone("sam")
    with psycopg.connect(admin_db, autocommit=True) as conn:
        workspace = conn.execute(
            "INSERT INTO workspaces (kind, name) VALUES ('personal', 'Team') RETURNING id"
        ).fetchone()
        assert workspace is not None
        for email, role in ((asha, "owner"), (sam, "member")):
            user = conn.execute(
                "INSERT INTO users (email, name) VALUES (%s, %s) RETURNING id", (email, role)
            ).fetchone()
            assert user is not None
            conn.execute(
                "INSERT INTO memberships (workspace_id, user_id, role) VALUES (%s, %s, %s)",
                (workspace[0], user[0], role),
            )
    marker = await seed(ingest_pool)
    with signed_in_client(sam) as client:
        contract(client, f"Example Health {marker}")
        assert len(notes(client, marker, "React Engineer")) == 1
    with signed_in_client(asha) as client:
        assert notes(client, marker, "React Engineer") == []


async def test_job_detail_needs_sign_in(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        response = client.get(f"/api/v1/jobs/{uuid7()}")
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"
