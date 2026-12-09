"""H10 LinkedIn vs resume: rules only, no AI, nothing stored. Mismatches in employers, titles,
dates and profile skills, as plain sentences. Fictional text only."""

from datetime import date
from uuid import uuid7

from careeros_api.linkedin import check
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.files import pdf_with_lines

RESUME = """Ravi Kumar
Experience
Data Engineer, Example Bank | Jan 2021 - Present
- Built pipelines in Spark.
Software Engineer, Example Shop | Jun 2018 - Dec 2020
- Wrote Java services.
Education
B.Tech, Example University | 2014 - 2018
"""

LINKEDIN = """About
I build data platforms.
Experience
Example Bank
Senior Data Engineer
Jan 2021 - Present
Example Health
Analyst
Mar 2017 - May 2018
"""


def test_h10_resume_roles_come_from_dated_lines_in_experience() -> None:
    roles = check.resume_roles(RESUME, today=date(2026, 12, 9))
    assert roles == [
        {"employer": "Example Bank", "role": "Data Engineer", "start": "2021-01", "end": "present"},
        {
            "employer": "Example Shop",
            "role": "Software Engineer",
            "start": "2018-06",
            "end": "2020-12",
        },
    ]


def test_h10_linkedin_pdf_layout_reads_company_title_dates() -> None:
    roles = check.linkedin_roles(LINKEDIN, today=date(2026, 12, 9))
    assert [(r["employer"], r.get("role"), r.get("start")) for r in roles] == [
        ("Example Bank", "Senior Data Engineer", "2021-01"),
        ("Example Health", "Analyst", "2017-03"),
    ]


def test_h10_mismatches_are_plain_sentences() -> None:
    found = check.compare(LINKEDIN, RESUME, skills=["Spark", "Kubernetes"], today=date(2026, 12, 9))
    assert found == [
        "Example Bank: LinkedIn title is Senior Data Engineer; your resume says Data Engineer.",
        "LinkedIn lists Example Health; your resume does not name it.",
        "Example Shop is on your resume but not on LinkedIn.",
        "Your profile lists Spark, Kubernetes; LinkedIn does not mention them.",
    ]


def test_h10_a_year_alone_agrees_with_a_month_in_that_year() -> None:
    linkedin = "Example Bank\nData Engineer\n2021 - Present\n"
    resume = "Experience\nData Engineer, Example Bank | Jan 2021 - Present\n"
    assert check.compare(linkedin, resume, skills=[], today=date(2026, 12, 9)) == []


def test_h10_unreadable_linkedin_text_gives_no_comparison() -> None:
    found = check.compare("just some words", RESUME, skills=["Spark"], today=date(2026, 12, 9))
    assert found == []


def test_h10_the_api_reads_the_newest_resume_and_stores_nothing(world: World) -> None:
    email = f"linkedin-{uuid7().hex[-10:]}@example.com"
    with signed_in_client(email) as client:
        no_resume = client.post("/api/v1/linkedin-check", json={"text": LINKEDIN})
        pdf = pdf_with_lines(*RESUME.strip().splitlines())
        uploaded = client.post(
            "/api/v1/resumes", files={"file": ("cv.pdf", pdf, "application/pdf")}
        )
        assert uploaded.status_code == 201, uploaded.text
        found = client.post("/api/v1/linkedin-check", json={"text": LINKEDIN})
        too_long = client.post("/api/v1/linkedin-check", json={"text": "x" * 20_001})
    assert no_resume.status_code == 200
    assert no_resume.json()["mismatches"] == []
    assert no_resume.json()["resume_roles"] == 0
    body = found.json()
    assert body["linkedin_roles"] == 2
    assert body["resume_roles"] == 2
    assert "LinkedIn lists Example Health; your resume does not name it." in body["mismatches"]
    assert body["note"].startswith("Rules only")
    assert too_long.status_code == 422


def test_h10_en_and_em_dashes_read_like_a_hyphen() -> None:
    today = date(2026, 12, 9)
    en = check.role_details("Software Engineer, Acme Corp | Mar 2020 – Jun 2023", today)  # noqa: RUF001 (the en dash is the point)
    em = check.role_details("Software Engineer — Acme Corp, 2019 — Present", today)
    assert en == {
        "employer": "Acme Corp",
        "role": "Software Engineer",
        "start": "2020-03",
        "end": "2023-06",
    }
    assert (em["employer"], em["start"], em["end"]) == ("Acme Corp", "2019", "present")


def test_h10_a_date_in_the_future_is_dropped_not_trusted() -> None:
    later = check.role_details(
        "Data Engineer, Example Bank | Jan 2031 - Present", date(2026, 12, 9)
    )
    assert later == {"employer": "Example Bank", "role": "Data Engineer"}


def test_h10_dates_without_spaces_are_read_not_a_crash() -> None:
    today = date(2026, 12, 9)
    joined = check.role_details("Data Engineer, Example Bank | Jan 2020to Present", today)
    years = check.role_details("Data Engineer, Example Bank | 2019to2021", today)
    assert (joined["start"], joined["end"]) == ("2020-01", "present")
    assert (years["start"], years["end"]) == ("2019", "2021")
    assert check.compare("Example Bank\nData Engineer\n2019to2021", "", [], today) == [
        "LinkedIn lists Example Bank; your resume does not name it."
    ]


def test_h10_a_year_alone_and_a_month_in_the_same_year_are_kept() -> None:
    kept = check.role_details("Data Engineer, Example Bank | May 2020 - 2020", date(2026, 12, 9))
    assert (kept["start"], kept["end"]) == ("2020-05", "2020")


def test_h10_odd_date_text_never_crashes() -> None:
    today = date(2026, 12, 9)
    odd = [
        "2019to2021", "2019 to2021", "Jan 2020to Present", "13/2020 - 2021", "Sept. 2019 – now",  # noqa: RUF001 (the en dash is the point)
        "2020-2019", "May 2020 - 2020", "0000 - 9999", "Feb 2026 - Dec 2026", "2026 - present",
    ]  # fmt: skip
    for line in odd:
        check.role_details(f"Data Engineer, Example Bank | {line}", today)
        check.compare(f"Example Bank\nData Engineer\n{line}", f"Experience\n{line}", [], today)
