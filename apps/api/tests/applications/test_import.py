"""Applications from a spreadsheet: a preview that saves nothing, then only what you confirm."""

import io
import time
import zipfile
from datetime import UTC, date, datetime, timedelta
from typing import Any
from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from psycopg_pool import AsyncConnectionPool

from careeros_api.applications.importer import read_rows
from careeros_api.platform.errors import AppError
from tests.applications.test_tracker import job_ids
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

PREVIEW = "/api/v1/applications/import/preview"
IMPORT = "/api/v1/applications/import"


def marker() -> str:
    return f"zq{uuid7().hex[-10:]}"


def csv_file(text: str, name: str = "applications.csv") -> dict[str, Any]:
    return {"file": (name, text.encode(), "text/csv")}


def preview(client: TestClient, text: str, **mapping: str) -> dict[str, Any]:
    response = client.post(PREVIEW, files=csv_file(text), data=mapping)
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def to_create(body: dict[str, Any]) -> list[dict[str, Any]]:
    fields = ("company", "title", "link", "stage", "applied_on", "notes")
    return [{f: row[f] for f in fields} for row in body["rows"] if row["action"] == "create"]


def mine(client: TestClient, m: str) -> list[dict[str, Any]]:
    items = client.get("/api/v1/applications", params={"limit": 100}).json()["items"]
    return [a for a in items if m in (a["job"]["company_name"] or "") + a["job"]["title"]]


async def test_co_trk_01_preview_guesses_the_columns_and_saves_nothing(world: World) -> None:
    m = marker()
    text = (
        "Company Name,Job Title,Job Link,Status,Date Applied,Notes,Recruiter\r\n"
        f"Example Bank {m},Data Engineer,https://jobs.example.com/{m}/a?utm_source=x#top,"
        "Interviewing,2026-11-02,Spoke to Lina,Sam\r\n"
        f"Example Health {m},Java Developer,,,11/20/2026,,\r\n"
    )
    with signed_in_client("ravi@example.com") as client:
        body = preview(client, text)
        assert mine(client, m) == []
    assert body["headers"] == [
        "Company Name",
        "Job Title",
        "Job Link",
        "Status",
        "Date Applied",
        "Notes",
        "Recruiter",
    ]
    assert body["mapping"] == {
        "company": "Company Name",
        "title": "Job Title",
        "link": "Job Link",
        "stage": "Status",
        "applied_on": "Date Applied",
        "notes": "Notes",
    }
    assert body["rows"] == [
        {
            "line": 2,
            "action": "create",
            "reason": None,
            "company": f"Example Bank {m}",
            "title": "Data Engineer",
            "link": f"https://jobs.example.com/{m}/a",
            "stage": "interview",
            "applied_on": "2026-11-02",
            "notes": "Spoke to Lina",
        },
        {
            "line": 3,
            "action": "create",
            "reason": None,
            "company": f"Example Health {m}",
            "title": "Java Developer",
            "link": None,
            "stage": "applied",
            "applied_on": "2026-11-20",
            "notes": None,
        },
    ]


async def test_co_trk_01_preview_says_why_a_row_is_skipped(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    seeded = await seed(ingest_pool)
    m = marker()
    tomorrow_plus = (datetime.now(UTC).date() + timedelta(days=3)).isoformat()
    with signed_in_client("ravi@example.com") as client:
        tracked = client.post("/api/v1/applications", json={"job_id": job_ids(client, seeded)[0]})
        assert tracked.status_code == 201
        tracked_job = tracked.json()["job"]
        text = (
            "company,role,url,date\n"
            f",Lonely Title {m},,\n"
            f"Example Bank {m},,,\n"
            f"Example Bank {m},Analyst,,someday\n"
            f"Example Bank {m},Planner,,{tomorrow_plus}\n"
            f"Example Bank {m},Tester,javascript:alert(1),\n"
            f"Somebody {m},Anything,https://JOBS.example.com/{seeded}/3?utm_source=x,\n"
            f"{tracked_job['company_name']},{tracked_job['title'].upper()},,\n"
            f"Example Bank {m},Data Engineer,https://jobs.example.com/{m}/x,\n"
            f"Example Bank {m},Data Engineer,,\n"
            f"Other Co {m},Other Role,https://jobs.example.com/{m}/x#again,\n"
            ",,,\n"
        )
        body = preview(client, text)
    reasons = [(row["line"], row["action"], row["reason"]) for row in body["rows"]]
    assert reasons == [
        (2, "skip", "no_company_or_title"),
        (3, "skip", "no_company_or_title"),
        (4, "skip", "bad_date"),
        (5, "skip", "bad_date"),
        (6, "skip", "bad_link"),
        (7, "skip", "already_tracked"),  # the saved job's own link
        (8, "skip", "already_tracked"),
        (9, "create", None),
        (10, "skip", "repeated_in_file"),
        (11, "skip", "repeated_in_file"),
    ]


async def test_co_trk_01_cells_that_excel_would_run_lose_their_formula_start(world: World) -> None:
    m = marker()
    text = (
        "Company,Title,Notes\n"
        f'"=HYPERLINK(""https://evil.example"",""{m}"")",+Lead {m},@SUM(1)\n'
        f"-Example Bank {m},  Data\tEngineer  ,=1+2\n"
    )
    with signed_in_client("ravi@example.com") as client:
        rows = preview(client, text)["rows"]
    assert [(r["company"], r["title"], r["notes"]) for r in rows] == [
        (f'HYPERLINK("https://evil.example","{m}")', f"Lead {m}", "SUM(1)"),
        (f"Example Bank {m}", "Data Engineer", "1+2"),
    ]


async def test_co_trk_01_the_person_can_choose_the_columns(world: World) -> None:
    m = marker()
    text = f"Employer,Client,Position,Stage\nVendor {m},Example Bank {m},Analyst,Rejected\n"
    with signed_in_client("ravi@example.com") as client:
        guessed = preview(client, text)
        chosen = preview(client, text, company="Client", stage="-")
    assert guessed["mapping"]["company"] == "Employer"
    assert guessed["rows"][0]["stage"] == "rejected"
    assert chosen["mapping"]["company"] == "Client"
    assert chosen["mapping"]["stage"] is None
    assert chosen["rows"][0]["company"] == f"Example Bank {m}"
    assert chosen["rows"][0]["stage"] == "applied"


async def test_co_trk_01_an_excel_file_is_read_with_its_dates(world: World) -> None:
    m = marker()
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["Company", "Title", "Applied", "Status"])
    sheet.append([f"Example Bank {m}", "Data Engineer", datetime(2026, 10, 5, 0, 0), "Offer"])
    sheet.append([None, None, None, None])
    sheet.append([f"Example Health {m}", 1234, date(2026, 10, 6), "screening"])
    data = io.BytesIO()
    book.save(data)
    xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    with signed_in_client("ravi@example.com") as client:
        response = client.post(PREVIEW, files={"file": ("tracker.xlsx", data.getvalue(), xlsx)})
    assert response.status_code == 200, response.text
    rows = response.json()["rows"]
    assert [(r["line"], r["title"], r["applied_on"], r["stage"]) for r in rows] == [
        (2, "Data Engineer", "2026-10-05", "offer"),
        (4, "1234", "2026-10-06", "screening"),
    ]


LINKEDIN_HEAD = (
    "Application Date,Contact Email,Contact Phone Number,Company Name,Job Title,Job Url,"
    "Resume Name,Question And Answers"
)


async def test_co_prof_06_linkedin_job_applications_file_is_read(world: World) -> None:
    m = marker()
    text = "\n".join(
        [
            LINKEDIN_HEAD,
            f'"12/5/24, 10:31 AM",ravi@example.com,555-0100,Example Bank {m},Backend Engineer,'
            f'https://www.linkedin.com/jobs/view/{m[2:]}1/,Ravi resume.pdf,"Q: Years? A: 5"',
            f'"11/7/26, 1:02 PM",ravi@example.com,,Example Health {m},Data Analyst,'
            f"https://www.linkedin.com/jobs/view/{m[2:]}2/?trk=x&utm_source=y,,",
        ]
    )
    with signed_in_client("ravi@example.com") as client:
        body = preview(client, text)
    assert body["format"] == "linkedin"
    assert body["month_first_dates"] is True
    assert body["mapping"] == {
        "company": "Company Name",
        "title": "Job Title",
        "link": "Job Url",
        "stage": None,
        "applied_on": "Application Date",
        "notes": None,
    }
    assert "ravi@example.com" not in str(body["rows"])  # contact details are never read
    assert (
        [
            (r["action"], r["company"], r["title"], r["stage"], r["applied_on"], r["link"])
            for r in body["rows"]
        ]
        == [
            (
                "create",
                f"Example Bank {m}",
                "Backend Engineer",
                "applied",
                "2024-12-05",  # month first: 5 December, never 12 May
                f"https://www.linkedin.com/jobs/view/{m[2:]}1/",
            ),
            (
                "create",
                f"Example Health {m}",
                "Data Analyst",
                "applied",
                "2026-11-07",
                f"https://www.linkedin.com/jobs/view/{m[2:]}2/?trk=x",
            ),
        ]
    )


async def test_co_prof_06_the_whole_linkedin_archive_is_read_applications_and_saved_jobs(
    world: World,
) -> None:
    m = marker()
    applications = "\n".join(
        [
            LINKEDIN_HEAD,
            f'"12/5/24, 10:31 AM",ravi@example.com,555-0100,Example Bank {m},Backend Engineer,'
            f"https://www.linkedin.com/jobs/view/{m[2:]}1/,Ravi resume.pdf,",
        ]
    )
    saved = "\n".join(
        [
            "Job Url,Job Title,Company Name,Saved Date",
            f"https://www.linkedin.com/jobs/view/{m[2:]}2/,Data Analyst,Example Health {m},"
            '"11/7/26, 1:02 PM"',
        ]
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("Jobs/Job Applications.csv", applications)
        archive.writestr("Jobs/Saved Jobs.csv", saved)
        archive.writestr("messages.csv", "FROM,TO,CONTENT\nrecruiter@example.com,ravi,call me")
    with signed_in_client("ravi@example.com") as client:
        body = client.post(
            PREVIEW,
            files={"file": ("Basic_LinkedInDataExport.zip", buffer.getvalue(), "application/zip")},
        ).json()
        other = client.post(PREVIEW, files={"file": ("x.zip", xlsx_with(), "application/zip")})
    assert body["format"] == "linkedin"
    assert body["mapping"]["stage"] == "Status"
    assert "recruiter@example.com" not in str(body)  # only the two job files are read
    assert [
        (r["action"], r["company"], r["title"], r["stage"], r["applied_on"]) for r in body["rows"]
    ] == [
        ("create", f"Example Bank {m}", "Backend Engineer", "applied", "2024-12-05"),
        ("create", f"Example Health {m}", "Data Analyst", "saved", None),
    ]
    # A zip without the two job files (here a workbook renamed) is not a LinkedIn archive.
    assert other.status_code == 415


async def test_co_prof_06_a_damaged_linkedin_archive_is_refused_not_a_crash(world: World) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_STORED) as archive:
        archive.writestr("Jobs/Job Applications.csv", LINKEDIN_HEAD + "\nx,y,z,w,v,u,t,s")
    damaged = buffer.getvalue().replace(
        b"\nx,y,z", b"\nQ,y,z"
    )  # the stored bytes no longer match the CRC
    with signed_in_client("ravi@example.com") as client:
        response = client.post(PREVIEW, files={"file": ("export.zip", damaged, "application/zip")})
    assert response.status_code == 415


async def test_co_trk_01_preview_says_when_dates_were_read_month_first(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        slashes = preview(client, "Title,Company,Applied\nRole,Example Bank,11/3/2026\n")
        iso = preview(client, "Title,Company,Applied\nRole,Example Bank,2026-11-03\n")
    assert (slashes["format"], slashes["month_first_dates"]) == ("spreadsheet", True)
    assert slashes["rows"][0]["applied_on"] == "2026-11-03"
    assert (iso["format"], iso["month_first_dates"]) == ("spreadsheet", False)


async def test_co_trk_01_other_files_too_big_files_and_too_many_rows_are_refused(
    world: World,
) -> None:
    many = "Company,Title\n" + "".join(f"Example Bank,Role {n}\n" for n in range(2001))
    with signed_in_client("ravi@example.com") as client:
        pdf = client.post(PREVIEW, files={"file": ("cv.pdf", b"%PDF-1.7", "application/pdf")})
        fake = client.post(PREVIEW, files={"file": ("x.xlsx", b"not a zip", "text/plain")})
        binary = client.post(PREVIEW, files=csv_file("a,b\n\x00\x01", "x.csv"))
        big = client.post(PREVIEW, files=csv_file("a" * 2_000_001))
        rows = client.post(PREVIEW, files=csv_file(many))
    assert [r.status_code for r in (pdf, fake, binary)] == [415, 415, 415]
    assert pdf.json()["error"]["code"] == "unsupported_media_type"
    assert [r.status_code for r in (big, rows)] == [413, 413]
    assert rows.json()["error"]["code"] == "payload_too_large"


def xlsx_with(**members: bytes) -> bytes:
    """A real two-row workbook with some of its zip members replaced."""
    book = Workbook()
    sheet = book.active
    assert sheet is not None
    sheet.append(["Company", "Title"])
    sheet.append(["Example Bank", "Data Engineer"])
    out = io.BytesIO()
    book.save(out)
    with zipfile.ZipFile(io.BytesIO(out.getvalue())) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    # The replaced members go first, so their zip headers are the first ones in the file.
    replaced = {
        name.replace("__", "/").replace("_xml", ".xml"): data for name, data in members.items()
    }
    parts = replaced | {name: data for name, data in parts.items() if name not in replaced}
    hostile = io.BytesIO()
    with zipfile.ZipFile(hostile, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    return hostile.getvalue()


def sheet_with_empty_rows(count: int) -> bytes:
    plain = xlsx_with()
    with zipfile.ZipFile(io.BytesIO(plain)) as archive:
        xml = archive.read("xl/worksheets/sheet1.xml")
    return xml.replace(b"</sheetData>", b"<row/>" * count + b"</sheetData>")


def refused_quickly(data: bytes) -> AppError:
    started = time.perf_counter()
    with pytest.raises(AppError) as refused:
        read_rows("tracker.xlsx", data)
    assert time.perf_counter() - started < 3, "a hostile file must be refused before parsing"
    return refused.value


def test_co_trk_01_a_small_xlsx_that_unpacks_huge_is_refused_unread() -> None:
    data = xlsx_with(xl__worksheets__sheet1_xml=sheet_with_empty_rows(4_000_000))
    assert len(data) < 2_000_000  # passes the upload cap
    assert refused_quickly(data).code == "payload_too_large"


def test_co_trk_01_one_giant_shared_string_is_refused_unread() -> None:
    shared = (
        b'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="1"'
        b' uniqueCount="1"><si><t>' + b"a" * 12_000_000 + b"</t></si></sst>"
    )
    data = xlsx_with(xl__sharedStrings_xml=shared)
    assert len(data) < 2_000_000
    assert refused_quickly(data).code == "payload_too_large"


def test_co_trk_01_empty_rows_count_toward_the_row_limit() -> None:
    data = xlsx_with(xl__worksheets__sheet1_xml=sheet_with_empty_rows(100_000))
    assert refused_quickly(data).code == "payload_too_large"


def test_co_trk_01_an_xlsx_whose_zip_sizes_lie_is_refused() -> None:
    body = bytearray(xlsx_with(xl__worksheets__sheet1_xml=sheet_with_empty_rows(300_000)))
    for signature, size_at in ((b"PK\x03\x04", 22), (b"PK\x01\x02", 24)):
        start = body.find(signature)
        body[start + size_at : start + size_at + 4] = (10).to_bytes(4, "little")
    assert refused_quickly(bytes(body)).code == "unsupported_media_type"


async def test_co_trk_01_a_zip_bomb_upload_gets_413(world: World) -> None:
    data = xlsx_with(xl__worksheets__sheet1_xml=sheet_with_empty_rows(4_000_000))
    xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    with signed_in_client("ravi@example.com") as client:
        response = client.post(PREVIEW, files={"file": ("bomb.xlsx", data, xlsx)})
    assert response.status_code == 413


async def test_co_trk_01_import_creates_the_confirmed_rows_once(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    seeded = await seed(ingest_pool)
    m = marker()
    text = (
        "Company,Title,Link,Status,Applied,Notes\n"
        f"Example Bank {m},Data Engineer,,Interview,2026-11-02,Spoke to Lina\n"
        f"Example Health {m},Analyst,,Saved,2026-11-03,\n"
        f"Anything {m},Java,https://jobs.example.com/{seeded}/1,Applied,,\n"
    )
    with signed_in_client("ravi@example.com") as client:
        rows = to_create(preview(client, text))
        first = client.post(IMPORT, json={"rows": rows})
        again = client.post(IMPORT, json={"rows": rows})
        made = {a["job"]["title"]: a for a in mine(client, m)}
        public = [
            a
            for a in client.get("/api/v1/applications", params={"limit": 100}).json()["items"]
            if a["job"]["id"] == job_ids(client, seeded)[2]
        ]
        timeline = client.get(f"/api/v1/applications/{made['Data Engineer']['id']}/timeline")
        after = preview(client, text)
    assert first.status_code == 200, first.text
    assert first.json() == {"created": 3, "skipped": 0}
    assert again.json() == {"created": 0, "skipped": 3}
    assert set(made) == {"Data Engineer", "Analyst"}
    engineer = made["Data Engineer"]
    assert engineer["stage"] == "interview"
    assert engineer["job"]["company_name"] == f"Example Bank {m}"
    assert engineer["applied_at"].startswith("2026-11-02")
    assert made["Analyst"]["stage"] == "saved"
    assert made["Analyst"]["applied_at"] is None
    assert [a["stage"] for a in public] == ["applied"]  # the link was a job we already had
    events = timeline.json()["items"]
    assert {(e["type"], e["to_stage"], e["note"]) for e in events} == {
        ("stage_changed", "interview", None),
        ("note", None, "Spoke to Lina"),
    }
    assert {row["reason"] for row in after["rows"]} == {"already_tracked"}


async def test_co_trk_01_import_checks_the_rows_again(world: World) -> None:
    m = marker()
    rows = [
        {"company": f"=Example Bank {m}", "title": "Planner", "stage": "applied"},
        {"company": f"Example Bank {m}", "title": "planner", "stage": "applied"},
        {"company": " ", "title": "Nobody", "stage": "applied"},
        {"company": f"Example Bank {m}", "title": "Linker", "link": "http://127.0.0.1/x"},
    ]
    with signed_in_client("ravi@example.com") as client:
        response = client.post(IMPORT, json={"rows": rows})
        made = mine(client, m)
        bad = client.post(IMPORT, json={"rows": [{"company": "x", "title": "y", "stage": "hired"}]})
    assert response.json() == {"created": 1, "skipped": 3}
    assert [(a["job"]["company_name"], a["stage"]) for a in made] == [
        (f"Example Bank {m}", "applied")
    ]
    assert bad.status_code == 422


async def test_h7_import_and_its_duplicates_stay_in_one_workspace(world: World) -> None:
    m = marker()
    text = f"Company,Title\nExample Bank {m},Data Engineer\n"
    with signed_in_client("ravi@example.com") as ravi:
        assert ravi.post(IMPORT, json={"rows": to_create(preview(ravi, text))}).json() == {
            "created": 1,
            "skipped": 0,
        }
    with signed_in_client("meera@example.com") as meera:
        theirs = preview(meera, text)
        assert mine(meera, m) == []
    assert [row["action"] for row in theirs["rows"]] == ["create"]


async def test_h7_import_needs_sign_in_and_the_csrf_token(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        client.headers.pop("X-CSRF-Token")
        no_csrf = client.post(PREVIEW, files=csv_file("Company,Title\nA,B\n"))
        client.cookies.clear()
        out = client.post(IMPORT, json={"rows": []})
    assert no_csrf.status_code == 403
    assert out.status_code == 401


def imported(title: str, stage: str, applied_on: date | None = None) -> dict[str, Any]:
    on = applied_on.isoformat() if applied_on else None
    return {"company": "Example Bank", "title": title, "stage": stage, "applied_on": on}


def test_co_trk_01_imported_timeline_rows_are_marked_as_imported(world: World) -> None:
    m = marker()
    with signed_in_client("ravi@example.com") as client:
        rows = [imported(f"Marked {m}", "interview", date(2026, 9, 10)) | {"notes": "From Lina"}]
        assert client.post(IMPORT, json={"rows": rows}).json()["created"] == 1
        (made,) = mine(client, f"Marked {m}")
        timeline = f"/api/v1/applications/{made['id']}/timeline"
        events = client.get(timeline).json()["items"]
        moved = client.patch(
            f"/api/v1/applications/{made['id']}",
            json={"stage": "offer"},
            headers={"If-Match": f'"{made["version"]}"'},
        )
        later = client.get(timeline).json()["items"]
    assert {(e["type"], e["imported"]) for e in events} == {
        ("stage_changed", True),
        ("note", True),
    }
    assert moved.status_code == 200, moved.text
    assert [e["imported"] for e in later if e["to_stage"] == "offer"] == [False]


def test_co_trk_01_imported_rows_never_bend_reply_timing(world: World) -> None:
    today = datetime.now(UTC).date()
    with signed_in_client(f"imp-{uuid7().hex[-10:]}@example.com") as client:
        rows = [imported("Interviewed Role", "interview", today - timedelta(days=60))]
        assert client.post(IMPORT, json={"rows": rows}).json()["created"] == 1
        numbers = client.get("/api/v1/insights", params={"days": 90}).json()
    assert numbers["applied"] == 1  # sent on the given applied date
    assert numbers["applied_to_interview"]["numerator"] == 1  # it still reached an interview
    assert numbers["timed_replies"] == 0  # but when the reply came is not known
    assert numbers["median_days_to_first_reply"] is None


def test_co_trk_01_old_imported_applications_are_not_follow_ups_due_at_once(world: World) -> None:
    today = datetime.now(UTC).date()
    with signed_in_client(f"imp-{uuid7().hex[-10:]}@example.com") as client:
        rows = [imported("Old Applied Role", "applied", today - timedelta(days=200))]
        assert client.post(IMPORT, json={"rows": rows}).json()["created"] == 1
        due = client.get("/api/v1/follow-ups").json()["items"]
    assert due == []
