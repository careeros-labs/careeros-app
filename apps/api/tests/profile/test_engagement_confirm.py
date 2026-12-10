"""Confirming contractor fields (CO-PARSE-02 part 2): the person confirms or fixes each entry's
draft; what they confirm is stored sealed with their own key, wins over the draft, and goes into
"Download everything". Every name is fictional."""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.account.service import build_export
from careeros_api.identity import Principal
from careeros_api.platform import crypto
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World
from tests.support.client import signed_in_client
from tests.support.files import pdf_with_lines

LINES = (
    "Ravi Kumar",
    "ravi@example.com",
    "Experience",
    "Client A Bank (via Vendor Y Staffing) | Data Engineer | Jan 2023 - Present",
    "- Built pipelines",
    "Environment: Python, Airflow",
)
MINE = {
    "employer_of_record": "Ravi Tech LLC",
    "client": "Client A Bank",
    "vendor": "Vendor Y Staffing",
    "implementation_partner": None,
    "tax_type": "c2c",
    "environment_tools": ["Python", "Airflow"],
}


def upload(client: TestClient) -> str:
    # A line of its own per upload: the same file again would return the earlier resume.
    pdf = pdf_with_lines(*LINES, f"Ref {uuid7().hex[-8:]}")
    made = client.post("/api/v1/resumes", files={"file": ("r.pdf", pdf, "x")})
    assert made.status_code in (200, 201), made.text
    return str(made.json()["id"])


def confirm(client: TestClient, resume_id: str, line: int, body: dict[str, Any]) -> Any:
    return client.put(f"/api/v1/resumes/{resume_id}/engagements/{line}", json=body)


def test_co_parse_02_a_confirmed_entry_wins_over_its_draft_and_is_sealed(
    world: World, admin_db: str
) -> None:
    with signed_in_client("ravi@example.com") as client:
        resume_id = upload(client)
        draft = client.get(f"/api/v1/resumes/{resume_id}/engagements").json()["items"][0]
        first = confirm(client, resume_id, 4, MINE)
        again = confirm(client, resume_id, 4, MINE | {"vendor": "Vendor Y Staffing Inc"})
        listed = client.get(f"/api/v1/resumes/{resume_id}/engagements").json()["items"]
    assert draft["confirmed"] is None
    assert draft["employer_of_record"] is None  # the resume does not name it
    assert first.status_code == 200, first.text
    assert (first.json()["confirmed"]["version"], again.json()["confirmed"]["version"]) == (1, 2)
    assert len(listed) == 1
    assert listed[0]["client"] == {"value": "Client A Bank", "line": 4}  # the draft stays
    confirmed = listed[0]["confirmed"]
    assert {k: confirmed[k] for k in MINE} == MINE | {"vendor": "Vendor Y Staffing Inc"}
    assert confirmed["confirmed_at"] is not None
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT fields_enc FROM resume_engagements WHERE resume_id = %s", (resume_id,)
        ).fetchone()
    assert row is not None
    assert b"Ravi Tech" not in bytes(row[0])


def test_co_parse_02_an_entry_the_parser_missed_can_be_confirmed_too(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        resume_id = upload(client)
        added = confirm(client, resume_id, 5, MINE | {"client": "Client B Retail"})
        listed = client.get(f"/api/v1/resumes/{resume_id}/engagements").json()["items"]
    assert added.status_code == 200, added.text
    assert [(i["line"], i["client"], i["confirmed"] is not None) for i in listed] == [
        (4, {"value": "Client A Bank", "line": 4}, False),
        (5, None, True),
    ]


@pytest.mark.parametrize(
    ("line", "body", "status"),
    [
        (99, MINE, 404),  # past the resume's last line
        (4, MINE | {"vendor": "Acct no. 98765432"}, 422),  # a sensitive number
        (4, MINE | {"tax_type": "cash"}, 422),
        (4, MINE | {"note": "extra"}, 422),
        (4, MINE | {"client": "x" * 201}, 422),
    ],
    ids=["past-the-end", "sensitive", "bad-tax-type", "unknown-field", "too-long"],
)
def test_co_parse_02_bad_confirmations_are_refused(
    world: World, line: int, body: dict[str, Any], status: int
) -> None:
    with signed_in_client("ravi@example.com") as client:
        assert confirm(client, upload(client), line, body).status_code == status


def test_co_parse_02_nobody_else_can_confirm_your_resume(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        resume_id = upload(client)
    with signed_in_client("meera@example.com") as client:
        assert confirm(client, resume_id, 4, MINE).status_code == 404
        assert client.get(f"/api/v1/resumes/{uuid7()}/engagements").status_code == 404


@pytest.mark.anyio
async def test_co_adm_01_export_holds_the_confirmed_entries_opened(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    client_name = f"Client {uuid7().hex[-8:]} Bank"
    with signed_in_client("ravi@example.com") as client:
        resume_id = upload(client)
        assert confirm(client, resume_id, 4, MINE | {"client": client_name}).status_code == 200
    who = Principal(world.ravi.user_id, world.ravi.workspace_id, b"")
    kek = crypto.load_kek(Settings(data_key=DATA_KEY))
    data = json.loads(await build_export(app_pool, kek, who, datetime.now(UTC)))
    assert client_name in [e["client"] for e in data["resume_engagements"]]


def test_co_parse_02_an_old_if_match_is_refused_so_two_tabs_never_overwrite(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        resume_id = upload(client)
        url = f"/api/v1/resumes/{resume_id}/engagements/4"
        early = client.put(url, json=MINE, headers={"If-Match": '"1"'})  # nothing confirmed yet
        first = client.put(url, json=MINE)
        stale = client.put(url, json=MINE | {"vendor": "Other"}, headers={"If-Match": '"0"'})
        fresh = client.put(url, json=MINE | {"vendor": "Other"}, headers={"If-Match": '"1"'})
    assert early.status_code == 409
    assert first.json()["confirmed"]["version"] == 1
    assert stale.status_code == 409
    assert (fresh.status_code, fresh.json()["confirmed"]["version"]) == (200, 2)
