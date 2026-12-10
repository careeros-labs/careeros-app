"""LinkedIn Connections import: the user's own export file, a preview first, contacts on Confirm.
Every file here is a fake one written by the test."""

from typing import Any
from uuid import uuid7

import anyio
import psycopg
import pytest
from fastapi.testclient import TestClient

from careeros_api.contacts.service import import_linkedin
from careeros_api.identity import Principal
from careeros_api.main import create_app
from careeros_api.platform import crypto
from careeros_api.platform.db import make_pool
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client

PREVIEW = "/api/v1/contacts/import/linkedin/preview"
CONFIRM = "/api/v1/contacts/import/linkedin"
# LinkedIn puts a few note lines above the header.
NOTES = (
    "Notes:\n"
    '"When exporting your connection data, you may notice that some of the email addresses are'
    ' missing."\n\n'
)
HEADER = "First Name,Last Name,URL,Email Address,Company,Position,Connected On\n"
PRIYA = (
    "Priya,Raman,https://www.linkedin.com/in/priya-example,priya@example.com,"
    "Example Staffing,Bench sales recruiter,12 Mar 2024\n"
)
SAM = "Sam,Ortiz,https://www.linkedin.com/in/sam-example,,Acme,Engineer,01 Jan 2023\n"
BAD_LINK = "Lina,Example,https://evil.com\\.linkedin.com/in/lina,,,,01 Jan 2023\n"
NO_NAME = ",,https://www.linkedin.com/in/nobody,,,,01 Jan 2023\n"
FORMULA = '"=HYPERLINK(""https://evil.example"")",Doe,,,"+1 Corp",,01 Jan 2023\n'


def connections(*rows: str) -> dict[str, Any]:
    body = (NOTES + HEADER + "".join(rows)).encode("utf-8-sig")
    return {"file": ("Connections.csv", body, "text/csv")}


def new_email() -> str:
    return f"imp-{uuid7().hex[-10:]}@example.com"


def names(client: TestClient) -> list[str]:
    items = client.get("/api/v1/contacts", params={"limit": 100}).json()["items"]
    return sorted(p["name"] for p in items)


def test_co_con_04_the_preview_sorts_rows_and_creates_nothing(world: World) -> None:
    with signed_in_client(new_email()) as client:
        made = {
            "name": "Sam O.",
            "role": "recruiter",
            "linkedin_url": "https://linkedin.com/in/sam-example",
        }
        assert client.post("/api/v1/contacts", json=made).status_code == 201
        preview = client.post(PREVIEW, files=connections(PRIYA, SAM, BAD_LINK, NO_NAME, PRIYA))
        after = names(client)
    assert preview.status_code == 200, preview.text
    body = preview.json()
    rows = [(r["line"], r["status"], r["name"]) for r in body["rows"]]
    assert rows == [
        (5, "new", "Priya Raman"),
        (6, "existing", "Sam Ortiz"),  # the same LinkedIn page, written another way
        (7, "bad", "Lina Example"),
        (8, "bad", ""),
        (9, "existing", "Priya Raman"),  # twice in the file
    ]
    assert body["counts"] == {"new": 1, "existing": 2, "bad": 2}
    assert body["has_contact_columns"] is True
    assert body["rows"][2]["reason"]
    assert body["rows"][3]["reason"]
    assert body["rows"][0]["company"] == "Example Staffing"
    assert after == ["Sam O."]  # nothing is created before Confirm


def test_co_con_04_confirm_creates_the_new_rows_once(world: World) -> None:
    with signed_in_client(new_email()) as client:
        first = client.post(CONFIRM, files=connections(PRIYA, SAM, BAD_LINK, FORMULA))
        again = client.post(CONFIRM, files=connections(PRIYA, SAM, BAD_LINK, FORMULA))
        people = client.get("/api/v1/contacts", params={"limit": 100}).json()["items"]
    assert first.status_code == 201, first.text
    assert first.json() == {"created": 3, "existing": 0, "bad": 1}
    assert again.json() == {"created": 0, "existing": 3, "bad": 1}
    by_name = {p["name"]: p for p in people}
    assert sorted(by_name) == ['=HYPERLINK("https://evil.example") Doe', "Priya Raman", "Sam Ortiz"]
    priya = by_name["Priya Raman"]
    assert (priya["source"], priya["role"]) == ("linkedin_export", "other")
    assert (priya["email"], priya["title"]) == ("priya@example.com", "Bench sales recruiter")
    # A cell that looks like a formula is kept as plain text, never run.
    assert by_name['=HYPERLINK("https://evil.example") Doe']["company"] == "+1 Corp"


def test_co_con_04_a_newer_export_without_contact_columns_still_imports(world: World) -> None:
    header = "First Name,Last Name,URL,Connected On\n"
    body = (
        NOTES + header + "Arjun,Example,https://www.linkedin.com/in/arjun,02 Feb 2025\n"
    ).encode()
    with signed_in_client(new_email()) as client:
        preview = client.post(PREVIEW, files={"file": ("Connections.csv", body, "text/csv")})
    assert preview.status_code == 200, preview.text
    assert preview.json()["has_contact_columns"] is False
    assert preview.json()["counts"]["new"] == 1


def test_co_con_04_other_files_are_refused(world: World) -> None:
    with signed_in_client(new_email()) as client:
        other = client.post(PREVIEW, files={"file": ("x.csv", b"Name,Phone\nRavi,1\n", "text/csv")})
        huge = client.post(PREVIEW, files={"file": ("x.csv", b"x" * (2_000_001), "text/csv")})
        many = client.post(PREVIEW, files=connections(*[SAM] * 5001))
    assert other.status_code == 422
    assert other.json()["error"]["code"] == "validation_failed"
    assert huge.status_code == 413
    assert many.status_code == 422


def test_h7_existing_means_only_the_workspaces_own_contacts(world: World) -> None:
    with signed_in_client("meera@example.com") as meera:
        made = {"name": "Priya", "role": "recruiter", "email": "priya@example.com"}
        assert meera.post("/api/v1/contacts", json=made).status_code == 201
    with signed_in_client(new_email()) as client:
        preview = client.post(PREVIEW, files=connections(PRIYA)).json()
    assert preview["counts"] == {"new": 1, "existing": 0, "bad": 0}


def test_co_con_04_not_signed_in_is_401(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        response = client.post(PREVIEW, files=connections(PRIYA))
    assert response.status_code == 401


@pytest.mark.anyio
async def test_co_con_04_two_imports_at_once_add_each_person_once(
    world: World, admin_db: str
) -> None:
    # Two transactions really at once (a double click, or two tabs), on two connections.
    tag = uuid7().hex[-10:]
    rows = [f"P{n},Example,https://www.linkedin.com/in/{tag}-{n},,,,\n" for n in range(20)]
    raw = (NOTES + HEADER + "".join(rows)).encode()
    meera = Principal(world.meera.user_id, world.meera.workspace_id, b"")
    kek = crypto.load_kek(Settings(data_key=DATA_KEY))
    before = imported(admin_db, world)
    pool = make_pool(as_role("careeros_app"), max_size=2)
    await pool.open()
    try:
        async with anyio.create_task_group() as group:
            for _ in range(2):
                group.start_soon(import_linkedin, pool, kek, meera, raw)
    finally:
        await pool.close()
    assert imported(admin_db, world) - before == 20


def imported(admin_db: str, world: World) -> int:
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT count(*) FROM contacts WHERE workspace_id = %s AND source = 'linkedin_export'",
            (world.meera.workspace_id,),
        ).fetchone()
    assert row is not None
    count: int = row[0]
    return count
