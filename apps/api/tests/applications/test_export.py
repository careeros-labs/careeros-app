"""The tracker as a CSV file Excel opens: right values, safe cells, only your own rows."""

import csv
import io
import json
from datetime import UTC, datetime
from uuid import uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from tests.applications.test_tracker import job_ids, move
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

EXPORT = "/api/v1/applications/export.csv"
HEADER = [
    "Job title",
    "Company",
    "Stage",
    "Saved at (UTC)",
    "Applied at (UTC)",
    "Last change (UTC)",
    "Workplace",
    "Pay",
    "Tax terms",
    "Job link",
    "Apply link",
]


def rows(body: bytes) -> list[list[str]]:
    return list(csv.reader(io.StringIO(body.decode("utf-8-sig"), newline="")))


def private_job(admin_db: str, workspace_id: object, title: str, company: str) -> str:
    """A job only this workspace sees, with any title (capture would clean it)."""
    facts = {"company_as_given": {"value": company, "quote": company, "source": "source_field"}}
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json, content_hash,"
            " first_seen_at, last_seen_at, owner_workspace_id, captured_by)"
            " VALUES ('capture', %s, 'https://x.example/job', %s, 't', '{}', '\\x00',"
            " now(), now(), %s, (SELECT m.user_id FROM memberships m WHERE m.workspace_id = %s))"
            " RETURNING id",
            (uuid7().hex, title, workspace_id, workspace_id),
        ).fetchone()
        assert row is not None
        conn.execute(
            "INSERT INTO job_facts (job_id, schema_version, rules_version, facts, enriched_at)"
            " VALUES (%s, 1, 'test', %s, now())",
            (row[0], json.dumps(facts)),
        )
    return str(row[0])


async def test_co_trk_01_export_has_a_header_and_one_row_per_application(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        java, data = job_ids(client, marker)[2], job_ids(client, marker)[0]
        applied = move(
            client, client.post("/api/v1/applications", json={"job_id": java}).json(), "applied"
        )
        client.post("/api/v1/applications", json={"job_id": data})
        response = client.get(EXPORT)
    assert response.status_code == 200, response.text
    assert response.content.startswith(b"\xef\xbb\xbf")  # the BOM: Excel then reads UTF-8
    assert b"\r\n" in response.content
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["cache-control"] == "no-store"
    today = datetime.now(UTC).date().isoformat()
    assert response.headers["content-disposition"] == (
        f'attachment; filename="careeros-applications-{today}.csv"'
    )
    table = rows(response.content)
    assert table[0] == HEADER
    mine = [row for row in table[1:] if marker in row[0]]
    assert [row[0] for row in mine] == [f"Data Analyst {marker}", f"Java Developer {marker}"]
    data_row, java_row = mine
    saved_at = datetime.fromisoformat(str(applied["created_at"])).astimezone(UTC)
    applied_at = datetime.fromisoformat(str(applied["applied_at"])).astimezone(UTC)
    assert java_row == [
        f"Java Developer {marker}",
        f"Example Health {marker}",
        "Applied",
        saved_at.strftime("%Y-%m-%d %H:%M"),
        applied_at.strftime("%Y-%m-%d %H:%M"),
        applied_at.strftime("%Y-%m-%d %H:%M"),
        "hybrid",
        "70-85 USD/hour",
        "c2c, w2",
        f"https://jobs.example.com/{marker}/1",
        f"https://jobs.example.com/{marker}/1/apply",
    ]
    assert data_row[2:3] + data_row[4:5] + data_row[6:9] == ["Saved", "", "", "", ""]
    assert data_row[10] == ""


async def test_co_trk_01_excel_formulas_are_never_run_and_odd_titles_survive(
    world: World, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    titles = {
        f'=HYPERLINK("https://evil.example","{marker}")': f'\'=HYPERLINK("https://evil.example","{marker}")',
        f"+1 {marker}": f"'+1 {marker}",
        f"-2 {marker}": f"'-2 {marker}",
        f"@x {marker}": f"'@x {marker}",
        f"\tTab {marker}": f"'\tTab {marker}",
        f"\rReturn {marker}": f"'\rReturn {marker}",
        f'Lead, "Data"\nEngineer {marker}': f'Lead, "Data"\nEngineer {marker}',
    }
    with signed_in_client("ravi@example.com") as client:
        for title in titles:
            job = private_job(admin_db, world.ravi.workspace_id, title, "=cmd|' /C calc'!A0")
            assert client.post("/api/v1/applications", json={"job_id": job}).status_code == 201
        response = client.get(EXPORT)
    mine = {row[0]: row for row in rows(response.content) if marker in row[0]}
    assert set(mine) == set(titles.values())
    assert {row[1] for row in mine.values()} == {"'=cmd|' /C calc'!A0"}
    assert b'"Lead, ""Data""\nEngineer ' in response.content  # quoted the csv way


async def test_h7_export_never_shows_another_workspaces_applications(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as ravi:
        ravi.post("/api/v1/applications", json={"job_id": job_ids(ravi, marker)[0]})
        assert marker in ravi.get(EXPORT).text
    with signed_in_client("meera@example.com") as meera:
        theirs = meera.get(EXPORT)
    assert theirs.status_code == 200
    assert marker not in theirs.text


async def test_h7_export_needs_sign_in(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        client.cookies.clear()
        response = client.get(EXPORT)
    assert response.status_code == 401
