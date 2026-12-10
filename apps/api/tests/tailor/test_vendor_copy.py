"""What did the vendor send in my name? The vendor's copy of the resume, compared with the version
the person sent: added skill lines with their proof, changed dates, changed or removed jobs.
Rules only, and the vendor's file is never kept. Fictional people and files only."""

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
from tests.support.timing import best_cpu_seconds
from tests.tailor.test_tailoring import KEY
from tests.tailor.test_versions import approved, client_name, job

pytestmark = pytest.mark.anyio

Pools = tuple[AsyncConnectionPool, AsyncConnectionPool, AsyncConnectionPool]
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
SKILLS = ["Kubernetes", "Docker", "Airflow", "Python"]


def proof(skill: str) -> Any:
    return LEVELS.get(skill.casefold(), "none")


def check(vendor: list[str]) -> Any:
    return vendor_copy.compare(SENT, vendor, proof, SKILLS)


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
    assert best_cpu_seconds(lambda: check(hostile), limit=0.5) < 0.5
    found = check(hostile)
    assert found.partial is True
    assert len(found.added) <= vendor_copy.MAX_ADDED

    mine, theirs = ["Example Bank 2010 - 2011"] * 1600, ["2010 - 2011"] * 4000
    assert (
        best_cpu_seconds(lambda: vendor_copy.compare(mine, theirs, proof, SKILLS), limit=0.5) < 0.5
    )
    found = vendor_copy.compare(mine, theirs, proof, SKILLS)
    assert len(found.roles_changed) <= vendor_copy.MAX_ADDED


LINA = [
    "Lina Example",
    "lina@example.com",
    "Experience",
    "Senior Engineer",
    "Example Bank",
    "Jan 2019 - Dec 2023",
    "Software Engineer",
    "Example Shop",
    "2016 - 2019",
    "Skills",
    "Python, SQL",
]
LAYOUTS = {
    "company, then title and dates": [
        "Lina Example",
        "Experience",
        "Example Bank",
        "Senior Engineer, Jan 2019 - Dec 2023",
        "Example Shop",
        "Software Engineer, 2016 - 2019",
    ],
    "company, city and dates, then title": [
        "Lina Example",
        "Experience",
        "Example Bank | Dallas | Jan 2019 - Dec 2023",
        "Senior Engineer",
        "Built nightly data pipelines for reporting",
        "Example Shop | Austin | 2016 - 2019",
        "Software Engineer",
        "Built the store's order services",
    ],
    "company, city, title, dates": [
        "Lina Example",
        "Experience",
        "Example Bank",
        "Dallas",
        "Senior Engineer",
        "Jan 2019 - Dec 2023",
        "Example Shop",
        "Austin",
        "Software Engineer",
        "2016 - 2019",
    ],
    "two jobs in one city": [
        "Professional Experience",
        "Example Bank, Dallas, Jan 2019 - Dec 2023",
        "Senior Engineer",
        "Example Shop, Dallas, 2016 - 2019",
        "Software Engineer",
    ],
}


@pytest.mark.parametrize("layout", LAYOUTS)
def test_n2_common_vendor_layouts_show_no_false_job_and_no_moved_dates(layout: str) -> None:
    found = vendor_copy.compare(LINA, LAYOUTS[layout], proof, SKILLS)
    assert (found.added, found.dates_changed, found.roles_changed) == ([], [], [])
    assert found.draft is None


def test_n2_dates_changed_on_one_job_stay_on_that_job() -> None:
    vendor = [
        line.replace("Jan 2019", "Jan 2018") for line in LAYOUTS["company, city, title, dates"]
    ]
    found = vendor_copy.compare(LINA, vendor, proof, SKILLS)
    assert [(d.employer, d.yours, d.theirs) for d in found.dates_changed] == [
        ("Example Bank", "2019-01 to 2023-12", "2018-01 to 2023-12")
    ]
    assert found.roles_changed == []


def test_n2_a_job_left_out_is_named_by_its_employer_not_its_city() -> None:
    sent = LAYOUTS["two jobs in one city"]
    found = vendor_copy.compare(sent, sent[:3], proof, SKILLS)
    assert found.roles_changed == ["Example Shop is in your resume but not in the vendor's copy."]
    assert found.dates_changed == []


def test_n2_years_count_per_skill() -> None:
    sent = [*SENT, "8 years of software experience, 2 years with Python"]
    vendor = [*sent, "8 years of Python."]
    found = vendor_copy.compare(sent, vendor, proof, SKILLS)
    assert [(a.text, a.skills) for a in found.added] == [("8 years of Python.", ["Python"])]


def test_n2_long_lines_are_read_whole() -> None:
    long = "Ran the data platform team " + "and its many reports " * 20
    sent = [*SENT, long + "on Kubernetes"]
    vendor = [*SENT, long + "on Kubernetes", long + "with Docker, 6 years"]
    found = vendor_copy.compare(sent, vendor, proof, SKILLS)
    assert [(a.skills, a.evidence) for a in found.added] == [(["Docker"], "mentioned")]
    assert found.added[0].text.startswith("…")
    assert "with Docker, 6 years" in found.added[0].text
    assert len(found.added[0].text) <= vendor_copy.MAX_LINE
    assert found.partial is False


def test_n2_a_claim_late_in_a_long_line_is_quoted_around_the_claim() -> None:
    sent = [*SENT, "Ran Kubernetes clusters"]
    line = "Worked on many platform projects " * 12 + "with 12 years of Kubernetes and more"
    found = vendor_copy.compare(sent, [*sent, line], proof, SKILLS)
    [quote] = [a.text for a in found.added]
    assert quote.startswith("…")
    assert "12 years of Kubernetes" in quote
    assert len(quote) <= vendor_copy.MAX_LINE


PROMOTION = [
    "Ravi Kumar",
    "Experience",
    "Senior Engineer",
    "Example Bank",
    "2021 - 2023",
    "Software Engineer",
    "Example Bank",
    "2016 - 2020",
    "Skills",
    "Python",
]


def promoted(*jobs: tuple[str, str]) -> list[str]:
    """The vendor's layout: the employer, then "title, dates"."""
    return [
        "Ravi Kumar",
        "Experience",
        *(x for t, d in jobs for x in ("Example Bank", f"{t}, {d}")),
    ]


def test_n2_two_jobs_at_one_employer_unchanged_show_nothing() -> None:
    vendor = promoted(("Senior Engineer", "2021 - 2023"), ("Software Engineer", "2016 - 2020"))
    found = vendor_copy.compare(PROMOTION, vendor, proof, SKILLS)
    assert (found.dates_changed, found.roles_changed, found.draft) == ([], [], None)


def test_n2_two_jobs_at_one_employer_title_and_start_changed() -> None:
    vendor = promoted(("Lead Engineer", "2021 - 2023"), ("Software Engineer", "2015 - 2020"))
    found = vendor_copy.compare(PROMOTION, vendor, proof, SKILLS)
    assert found.roles_changed == [
        "Example Bank (2021 to 2023): the vendor's copy says Lead Engineer; yours says Senior"
        " Engineer."
    ]
    assert [(d.employer, d.yours, d.theirs) for d in found.dates_changed] == [
        ("Example Bank", "2016 to 2020", "2015 to 2020")
    ]


def test_n2_two_jobs_at_one_employer_one_dropped_or_one_added() -> None:
    dropped = vendor_copy.compare(
        PROMOTION, promoted(("Senior Engineer", "2021 - 2023")), proof, SKILLS
    )
    assert dropped.roles_changed == [
        "Example Bank (2016 to 2020) is in your resume but not in the vendor's copy."
    ]
    extra = promoted(
        ("Senior Engineer", "2021 - 2023"),
        ("Software Engineer", "2016 - 2020"),
        ("Principal Architect", "2012 - 2016"),
    )
    added = vendor_copy.compare(PROMOTION, extra, proof, SKILLS)
    assert added.roles_changed == [
        "The vendor's copy lists Example Bank (2012 to 2016); your resume does not."
    ]
    assert "Example Bank (2012 to 2016): please remove this job." in (added.draft or "")


FILLER = ["Summary", *(["Delivered reports for the team on time"] * 1100)]


def test_n2_a_cut_vendor_copy_never_says_a_job_was_left_out() -> None:
    found = vendor_copy.compare(SENT, [*FILLER, *SENT[2:]], proof, SKILLS)
    assert (found.partial, found.roles_changed, found.draft) == (True, [], None)


def test_n2_a_cut_sent_version_never_asks_to_remove_a_job() -> None:
    found = vendor_copy.compare([*FILLER, *SENT[2:]], SENT, proof, SKILLS)
    assert (found.partial, found.roles_changed, found.draft) == (True, [], None)


def test_n2_nothing_is_flagged_as_added_when_the_sent_version_was_cut() -> None:
    sent = [*SENT, *(["Kept the nightly jobs running"] * 2000)]
    found = vendor_copy.compare(sent, [*SENT, "Kubernetes, 5 years"], proof, SKILLS)
    assert (found.added, found.partial) == ([], True)


def test_n2_lists_and_draft_are_capped() -> None:
    fake = [f"Engineer, Example Co {n}, 2010 - 2011" for n in range(13000)]
    found = vendor_copy.compare(SENT, [*SENT[:7], *fake], proof, SKILLS)
    assert 0 < len(found.roles_changed) <= vendor_copy.MAX_ADDED
    asks = [line for line in (found.draft or "").splitlines() if line.startswith("- ")]
    assert 0 < len(asks) <= vendor_copy.MAX_ADDED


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


async def test_h7_a_teammates_application_and_version_are_never_used(
    pools: Pools, world: World, admin_db: str
) -> None:
    """Sam shares Ravi's workspace (made by the admin; every workspace is personal today)."""
    file = {"file": ("v.docx", as_docx(VENDOR), "x/y")}
    with signed_in_client("sam@example.com", **KEY):
        pass  # Sam exists as a person
    with signed_in_client("ravi@example.com", **KEY) as client:
        s = await job(client, pools, client_name())
        version = await approved(client, pools, s)
        s2 = await job(client, pools, client_name())
        mine = client.post("/api/v1/applications", json={"job_id": s2.job_id}).json()
    with psycopg.connect(admin_db, autocommit=True) as conn:
        sam = conn.execute("SELECT id FROM users WHERE email = 'sam@example.com'").fetchone()
        assert sam is not None
        where = (world.ravi.workspace_id, sam[0])
        app = conn.execute(
            "INSERT INTO applications (workspace_id, user_id, job_id) VALUES (%s, %s, %s)"
            " RETURNING id",
            (*where, s.job_id),
        ).fetchone()
        # Sam's sent resume for the job of Ravi's application (a copy of Ravi's version's row).
        doc = conn.execute(
            "INSERT INTO documents (workspace_id, user_id, job_id, resume_id, kind, status,"
            " fact_check, lines_enc, prompt_version) SELECT %s, %s, %s, resume_id, kind, 'sent',"
            " fact_check, lines_enc, prompt_version FROM documents WHERE id = %s RETURNING id",
            (*where, s2.job_id, version["id"]),
        ).fetchone()
        assert app is not None
        assert doc is not None
        try:
            with signed_in_client("ravi@example.com", **KEY) as client:
                their_app = client.post(url(str(app[0])), files=file)
                their_version = client.post(
                    url(mine["id"]), files=file, data={"version_id": str(doc[0])}
                )
                no_fallback = client.post(url(mine["id"]), files=file)
        finally:
            conn.execute("DELETE FROM documents WHERE id = %s", (doc[0],))
            conn.execute("DELETE FROM applications WHERE id = %s", (app[0],))
    assert (their_app.status_code, their_version.status_code) == (404, 404)
    assert no_fallback.status_code == 422, no_fallback.text
