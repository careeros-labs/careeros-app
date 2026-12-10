"""What did the vendor send in my name? The vendor's copy of the resume, compared with the version
the person sent: added skill lines with their proof, changed dates, changed or removed jobs.
Rules only, and the vendor's file is never kept. Fictional people and files only."""

import time
from datetime import date
from typing import Any
from uuid import uuid7

import psycopg
import pytest
from psycopg import sql
from psycopg_pool import AsyncConnectionPool

from careeros_api.tailor import vendor_copy
from careeros_api.tailor.versions import as_docx
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.files import pdf_with_lines
from tests.tailor.test_tailoring import KEY
from tests.tailor.test_versions import approved, client_name, job

pytestmark = pytest.mark.anyio

Pools = tuple[AsyncConnectionPool, AsyncConnectionPool, AsyncConnectionPool]
TODAY = date(2026, 12, 10)
SENT = [
    "Ravi Kumar",
    "ravi@example.com | 555-0100",
    "Experience",
    "Data Engineer, Example Bank, 2022 - 2024",
    "- Built nightly Airflow pipelines that load 3 databases into Postgres",
    "Software Engineer, Example Shop, 2019 - 2021",
    "- Wrote Java services",
    "Skills",
    "Python, SQL, Airflow, Postgres",
]
LEVELS = {"airflow": "proven", "docker": "mentioned"}


def proof(skill: str) -> Any:
    return LEVELS.get(skill.casefold(), "none")


def check(vendor: list[str]) -> Any:
    return vendor_copy.compare(SENT, vendor, proof, ["Kubernetes", "Docker", "Airflow"], TODAY)


def test_n2_layout_and_wording_only_shows_nothing() -> None:
    vendor = [
        "RAVI KUMAR",
        "Submitted by Example Staffing",
        "PROFESSIONAL EXPERIENCE",
        "Client: Example Bank",
        "Role: Data Engineer",
        "Duration: 2022 \u2013 2024",
        "• Built nightly Airflow pipelines that load 3 databases into Postgres.",
        "Software Engineer, Example Shop, 2019 - 2021",
        "* wrote JAVA services",
        "Technical Skills",
        "Python; SQL; Airflow; Postgres",
    ]
    found = check(vendor)
    assert (found.added, found.dates_changed, found.roles_changed) == ([], [], [])
    assert found.draft is None


def test_n2_an_added_skill_line_is_flagged_with_its_proof() -> None:
    vendor = [*SENT, "Kubernetes, 5 years", "Docker and Kubernetes on AWS", "Airflow, 8 years"]
    found = check(vendor)
    assert [(a.text, a.skills, a.evidence) for a in found.added] == [
        ("Kubernetes, 5 years", ["Kubernetes"], "none"),
        ("Docker and Kubernetes on AWS", ["Kubernetes", "Docker"], "none"),
        ("Airflow, 8 years", ["Airflow"], "proven"),
    ]
    assert "Kubernetes, 5 years" in (found.draft or "")


def test_n2_changed_dates_and_titles_and_a_removed_employer() -> None:
    vendor = [
        "Ravi Kumar",
        "Experience",
        "Senior Data Engineer, Example Bank, 2021 - 2024",
        "- Built nightly Airflow pipelines that load 3 databases into Postgres",
    ]
    found = check(vendor)
    assert [(d.employer, d.yours, d.theirs) for d in found.dates_changed] == [
        ("Example Bank", "2022 to 2024", "2021 to 2024")
    ]
    assert found.roles_changed == [
        "Example Bank: the vendor's copy says Senior Data Engineer; yours says Data Engineer.",
        "Example Shop is in your resume but not in the vendor's copy.",
    ]
    draft = found.draft or ""
    assert draft.startswith("Hi [please fill: name],\n\nThanks for sharing the resume you will")
    assert "Example Bank: please keep my dates, 2022 to 2024." in draft
    assert "[please fill: your name]" in draft
    for word in ("fraud", "lie", "fake"):
        assert word not in draft.casefold().split()


def test_n2_an_employer_only_the_vendor_names_is_flagged() -> None:
    found = check([*SENT[:7], "Analyst, Example Health, 2017 - 2019", *SENT[7:]])
    assert found.roles_changed == ["The vendor's copy lists Example Health; your resume does not."]


def test_n2_hostile_text_is_fast_and_cut_short() -> None:
    hostile = ["Kubernetes " + "a" * 990 + " 2019 - 2021"] * 200 + ["  -  " * 200] * 200
    started = time.process_time()
    found = check(hostile)
    assert time.process_time() - started < 0.5
    assert found.partial is True
    assert len(found.added) <= vendor_copy.MAX_ADDED


# --- the endpoint, end to end ---------------------------------------------------------------


def row_counts(admin_db: str) -> dict[str, int]:
    """Every table's row count, read as the admin (no row-level security)."""
    with psycopg.connect(admin_db) as conn:
        names = [
            r[0]
            for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        ]
        return {
            n: conn.execute(
                sql.SQL("SELECT count(*) FROM {}").format(sql.Identifier(n))
            ).fetchone()[0]  # type: ignore[index]
            for n in names
        }


def url(application_id: str) -> str:
    return f"/api/v1/applications/{application_id}/vendor-resume-check"


VENDOR = [
    "RAVI KUMAR - submitted by Example Staffing",
    "Professional Experience",
    "Data Engineer, Example Bank, 2020 - 2024",
    "• Built nightly Airflow pipelines that load 3 databases into Postgres",
    "Kubernetes, 5 years",
    "Skills: Python, SQL, Airflow, Postgres",
]


async def test_n2_endpoint_compares_with_the_sent_version_and_keeps_nothing(
    pools: Pools, world: World, admin_db: str
) -> None:
    with signed_in_client("ravi@example.com", **KEY) as client:
        s = await job(client, pools, client_name())
        version = await approved(client, pools, s)
        app = client.post("/api/v1/applications", json={"job_id": s.job_id}).json()
        before = row_counts(admin_db)
        word = client.post(url(app["id"]), files={"file": ("v.docx", as_docx(VENDOR), "x/y")})
        after = row_counts(admin_db)
        pdf = client.post(
            url(app["id"]),
            files={"file": ("v.pdf", pdf_with_lines(*VENDOR[2:]), "application/pdf")},
            data={"version_id": version["id"]},
        )
        text = client.post(url(app["id"]), files={"file": ("v.txt", b"plain words", "text/plain")})
    assert word.status_code == 200, word.text
    body = word.json()
    assert body["version_id"] == version["id"]
    assert [(a["text"], a["evidence"]) for a in body["added"]] == [("Kubernetes, 5 years", "none")]
    assert body["dates_changed"] == [
        {"employer": "Example Bank", "yours": "2021 to 2024", "theirs": "2020 to 2024"}
    ]
    assert after == before  # the vendor's file and the answer are not kept anywhere
    assert pdf.status_code == 200, pdf.text
    assert pdf.json()["added"][0]["text"] == "Kubernetes, 5 years"
    assert text.json()["error"]["code"] == "unsupported_media_type"


async def test_n2_owner_checks_sign_in_csrf_and_no_version(pools: Pools, world: World) -> None:
    file = {"file": ("v.docx", as_docx(VENDOR), "x/y")}
    with signed_in_client("ravi@example.com", **KEY) as client:
        s = await job(client, pools, client_name())
        version = await approved(client, pools, s)
        app = client.post("/api/v1/applications", json={"job_id": s.job_id}).json()
        s2 = await job(client, pools, client_name())
        bare = client.post("/api/v1/applications", json={"job_id": s2.job_id}).json()
        unlinked = client.post(url(bare["id"]), files=file)
        picked = client.post(url(bare["id"]), files=file, data={"version_id": version["id"]})
        del client.headers["X-CSRF-Token"]
        no_csrf = client.post(url(app["id"]), files=file)
        client.cookies.clear()
        signed_out = client.post(url(app["id"]), files=file)
    with signed_in_client("meera@example.com", **KEY) as other:
        theirs = other.post(url(app["id"]), files=file)
        other_app = other.post("/api/v1/applications", json={"job_id": s.job_id}).json()
        their_version = other.post(
            url(other_app["id"]), files=file, data={"version_id": version["id"]}
        )
        missing = other.post(url(str(uuid7())), files=file)
    assert unlinked.status_code == 422
    assert unlinked.json()["error"]["code"] == "validation_failed"
    assert picked.status_code == 200, picked.text
    assert no_csrf.json()["error"]["code"] == "csrf_failed"
    assert signed_out.status_code == 401
    assert (theirs.status_code, their_version.status_code, missing.status_code) == (404, 404, 404)
