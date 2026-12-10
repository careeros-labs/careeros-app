"""The background-check sheet: each job on the newest resume with who paid the person (the
employer of record), the client and the vendor, every value with the line it came from. It only
re-orders the person's own data; nothing is guessed, stored or fetched. Every name is fictional."""

import re
import time
from datetime import UTC, date, datetime
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient

from careeros_api.profile import honesty
from careeros_api.profile.background_check import build
from careeros_api.profile.schemas import EngagementConfirmedOut
from tests.account.test_account import fresh_email
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.files import pdf_with_lines

TODAY = date(2026, 12, 1)
LINES = [
    "Ravi Kumar",
    "Experience",
    "Ravi Tech LLC (C2C) | Senior Data Engineer | Jan 2024 - Present",
    "Client: Example Bank | Vendor: Apex LLC",
    "- Led a team",
    "Example Retail | Data Engineer | Jan 2021 - Dec 2023",
    "- Built reports",
    "Example Health | Data Analyst | Jan 2019 - Dec 2021",
]


def confirmed(**fields: Any) -> EngagementConfirmedOut:
    return EngagementConfirmedOut(**fields, version=1, confirmed_at=datetime.now(UTC))


def value(v: Any) -> Any:
    return None if v is None else (v.value, v.line, v.source)


def test_bg_01_a_full_period_shows_each_value_with_its_line() -> None:
    sheet = build(None, LINES, {}, TODAY)
    first = sheet.periods[0]
    assert first.line == 3
    assert value(first.role) == ("Ravi Tech LLC (C2C) | Senior Data Engineer", 3, "resume")
    assert value(first.dates) == ("Jan 2024 - Present", 3, "resume")
    assert value(first.employer_of_record) == ("Ravi Tech LLC", 3, "resume")
    assert value(first.pay_type) == ("c2c", 3, "resume")
    assert value(first.client) == ("Example Bank", 4, "resume")
    assert value(first.vendor) == ("Apex LLC", 4, "resume")
    assert sheet.warnings == []  # the payroll company is on the resume


def test_bg_02_missing_values_stay_empty_never_guessed() -> None:
    retail = build(None, LINES, {}, TODAY).periods[1]
    assert value(retail.role) == ("Example Retail | Data Engineer", 6, "resume")
    # Never guessed from the client: the web shows "not recorded: add who paid you".
    assert (retail.employer_of_record, retail.client, retail.vendor, retail.pay_type) == (
        None,
        None,
        None,
        None,
    )


def test_bg_03_a_client_only_line_paid_by_another_company_gets_a_calm_note() -> None:
    mine = {6: confirmed(client="Example Retail", employer_of_record="Apex LLC", tax_type="w2")}
    sheet = build(None, LINES, mine, TODAY)
    retail = sheet.periods[1]
    assert value(retail.employer_of_record) == ("Apex LLC", 6, "confirmed")
    assert value(retail.client) == ("Example Retail", 6, "confirmed")
    assert [(w.kind, w.line) for w in sheet.warnings] == [("names_only_client", 6)]
    message = sheet.warnings[0].message
    assert "Example Retail" in message
    assert "Apex LLC" in message
    assert "usually list the company that paid you" in message
    words = set(re.findall(r"[a-z]+", message.lower()))
    assert not words & {"fail", "fails", "reject", "rejected", "lie", "fraud", "risk", "warning"}


def test_bg_04_no_note_when_the_client_paid_you_or_the_payer_is_on_the_line() -> None:
    same = {6: confirmed(client="Example Retail", employer_of_record="Example Retail Inc.")}
    assert build(None, LINES, same, TODAY).warnings == []
    lines = [*LINES[:5], "Example Retail (via Apex LLC) | Data Engineer | Jan 2021 - Dec 2023"]
    named = {6: confirmed(client="Example Retail", employer_of_record="Apex LLC")}
    assert build(None, lines, named, TODAY).warnings == []
    # A vendor alone says nothing about who paid: no guess, no note.
    vendor_only = {6: confirmed(client="Example Retail", vendor="Apex LLC")}
    assert build(None, LINES, vendor_only, TODAY).warnings == []


def retail_line(text: str) -> list[str]:
    return [*LINES[:5], f"{text} | Data Engineer | Jan 2021 - Dec 2023"]


@pytest.mark.parametrize(
    ("line", "payer", "note"),
    [
        ("Example Retail (via Apex)", "Apex LLC", None),
        ("Example Retail, paid by Apex, Inc.", "Apex LLC", None),
        ("Example Retail at Apexion", "Apex", "This line names only the client, Example Retail."),
        ("Contract role", "Apex LLC", "This line does not name who paid you."),
    ],
    ids=["via-short-name", "paid-by-with-suffix", "longer-word-is-not-the-payer", "no-client"],
)
def test_bg_10_the_payer_is_matched_as_whole_words_of_its_name(
    line: str, payer: str, note: str | None
) -> None:
    mine = {6: confirmed(client="Example Retail", employer_of_record=payer)}
    warnings = build(None, retail_line(line), mine, TODAY).warnings
    assert [w.message.split(" Background")[0] for w in warnings] == ([note] if note else [])


def test_bg_11_a_dates_only_line_takes_the_title_from_the_next_line() -> None:
    lines = ["Experience", "Jan 2022 - Present", "Senior Data Engineer", "- Built pipelines"]
    sheet = build(None, lines, {}, TODAY)
    assert value(sheet.periods[0].role) == ("Senior Data Engineer", 3, "resume")
    bare = build(None, ["Experience", "Jan 2022 - Present", "- Built pipelines"], {}, TODAY)
    assert bare.periods[0].role.value == ""  # the copy shows "[please fill: role]"


def test_bg_12_a_confirmed_line_inside_a_job_belongs_to_that_job() -> None:
    mine = {7: confirmed(client="Example Retail", employer_of_record="Apex LLC")}
    sheet = build(None, LINES, mine, TODAY)
    assert [p.line for p in sheet.periods] == [3, 6, 8]
    assert value(sheet.periods[1].employer_of_record) == ("Apex LLC", 7, "confirmed")


def test_bg_13_a_resume_longer_than_the_lines_read_says_so() -> None:
    assert build(None, LINES, {}, TODAY).more_lines is False
    long = [*LINES, *["- More work"] * honesty.MAX_DATE_LINES]
    assert build(None, long, {}, TODAY).more_lines is True


def test_bg_05_date_notes_are_linked_by_kind_not_written_again() -> None:
    sheet = build(None, LINES, {}, TODAY)
    assert [(p.line, p.date_checks) for p in sheet.periods] == [
        (3, []),
        (6, ["overlap"]),
        (8, ["overlap"]),
    ]
    assert "overlap from" not in sheet.model_dump_json()  # the message stays in date-checks


def test_bg_06_hostile_long_text_is_read_fast() -> None:
    hostile = [
        "Client: " + "Example Bank (via " * 2_000,
        "Ravi Tech LLC (C2C) " * 500 + "| Jan 2020 - Present",
        *["Data Engineer | Client: Example Bank | Jan 2020 - Dec 2021"] * 5_000,
        "x" * 200_000,
    ]
    best = 10.0
    for _ in range(3):
        started = time.process_time()
        build(None, hostile, {}, TODAY)
        best = min(best, time.process_time() - started)
    assert best < 0.5


def upload(client: TestClient, lines: list[str]) -> str:
    pdf = pdf_with_lines(*lines, f"Ref {uuid7().hex[-8:]}")
    made = client.post("/api/v1/resumes", files={"file": ("r.pdf", pdf, "application/pdf")})
    assert made.status_code in (200, 201), made.text
    return str(made.json()["id"])


def test_bg_07_the_api_reads_the_newest_resume_and_the_confirmed_lines(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        resume_id = upload(client, LINES)
        body = {"client": "Example Retail", "employer_of_record": "Apex LLC", "tax_type": "w2"}
        assert client.put(f"/api/v1/resumes/{resume_id}/engagements/6", json=body).is_success
        answer = client.get("/api/v1/resumes/background-check-sheet")
    assert answer.status_code == 200, answer.text
    sheet = answer.json()
    assert sheet["resume_id"] == resume_id
    assert [p["line"] for p in sheet["periods"]] == [3, 6, 8]
    assert sheet["periods"][1]["employer_of_record"] == {
        "value": "Apex LLC",
        "line": 6,
        "source": "confirmed",
    }
    assert [w["line"] for w in sheet["warnings"]] == [6]


def test_bg_08_no_resume_gives_an_empty_sheet_and_signed_out_is_401(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        empty = client.get("/api/v1/resumes/background-check-sheet")
        client.cookies.clear()
        signed_out = client.get("/api/v1/resumes/background-check-sheet")
    assert empty.status_code == 200, empty.text
    assert empty.json() == {"resume_id": None, "periods": [], "warnings": [], "more_lines": False}
    assert signed_out.status_code == 401


@pytest.fixture
def team(admin_db: str) -> tuple[str, str]:
    """Asha and Sam in one workspace, signed in as the app role by signed_in_client."""
    asha, sam = fresh_email(), fresh_email()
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
    return asha, sam


def test_bg_09_a_teammate_never_sees_your_sheet(team: tuple[str, str]) -> None:
    asha, sam = team
    with signed_in_client(sam) as client:
        upload(client, LINES)
    with signed_in_client(asha) as client:
        hers = client.get("/api/v1/resumes/background-check-sheet")
    assert hers.status_code == 200, hers.text
    assert hers.json() == {"resume_id": None, "periods": [], "warnings": [], "more_lines": False}
    assert "Example Bank" not in hers.text
