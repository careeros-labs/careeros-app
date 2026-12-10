"""CO-PARSE-04: a resume's job dates are read by code and checked; nothing is fixed. Fictional data.

Overlaps and gaps are normal in many careers (contracts overlap, people take time off), so they are
"check" notes for the person only, never errors.
"""

from datetime import date
from uuid import uuid7

from careeros_api.profile.honesty import GAP_MONTHS, MAX_NOTES, checked, date_checks
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.files import pdf_with_lines

TODAY = date(2026, 12, 10)


def kinds(lines: list[str]) -> list[str]:
    return [c.kind for c in date_checks(lines, TODAY)]


def test_co_parse_04_a_clean_timeline_gives_no_checks() -> None:
    lines = [
        "Ravi Kumar",
        "Experience",
        "Senior Data Engineer, Example Bank, Mar 2022 - Present",
        "- Built pipelines",
        "Data Engineer, Example Retail, Jan 2019 - Feb 2022",
        "- Wrote SQL",
    ]
    assert kinds(lines) == []


def test_co_parse_04_end_before_start_names_the_lines() -> None:
    lines = ["Experience", "Data Engineer, Example Retail, Jun 2021 - Jan 2020", "- Wrote SQL"]
    [check] = date_checks(lines, TODAY)
    assert check.kind == "end_before_start"
    assert check.lines == [2]
    assert "Jan 2020" in check.message
    assert "Jun 2021" in check.message


def test_co_parse_04_a_future_date_is_flagged() -> None:
    lines = ["Experience", "Data Engineer, Example Retail, Jan 2025 - Mar 2027"]
    assert kinds(lines) == ["future"]


def test_co_parse_04_years_without_months_are_noted_once_per_job() -> None:
    lines = ["Experience", "Data Engineer, Example Retail, 2019 - 2021"]
    assert kinds(lines) == ["no_month"]


def test_co_parse_04_an_overlap_is_a_check_not_an_error() -> None:
    lines = [
        "Experience",
        "Python Developer, Example Bank, Jan 2021 - Dec 2021",
        "Data Engineer, Example Retail, Jun 2021 - Mar 2022",
    ]
    [check] = date_checks(lines, TODAY)
    assert check.kind == "overlap"
    assert check.lines == [2, 3]
    assert "Jun 2021" in check.message
    assert "Dec 2021" in check.message
    assert "check" in check.message.lower()


def test_co_parse_04_a_job_change_in_one_month_is_not_an_overlap() -> None:
    lines = [
        "Experience",
        "Python Developer, Example Bank, Jan 2020 - Mar 2021",
        "Data Engineer, Example Retail, Mar 2021 - Present",
    ]
    assert kinds(lines) == []


def test_co_parse_04_a_long_gap_is_shown_without_pressure() -> None:
    lines = [
        "Experience",
        "Data Engineer, Example Retail, Mar 2022 - Present",
        "Python Developer, Example Bank, Jan 2019 - Jun 2021",
    ]
    [check] = date_checks(lines, TODAY)
    assert check.kind == "gap"
    assert check.lines == [3, 2]
    assert "8 months" in check.message  # Jul 2021 to Feb 2022
    assert "explain" not in check.message.lower()


def test_co_parse_04_a_break_of_gap_months_is_not_a_gap() -> None:
    assert GAP_MONTHS == 6
    lines = [
        "Experience",
        "Data Engineer, Example Retail, Aug 2021 - Present",  # Feb to Jul 2021: 6 months
        "Python Developer, Example Bank, Jan 2019 - Jan 2021",
    ]
    assert kinds(lines) == []


def test_co_parse_04_the_newest_resume_is_checked_through_the_api(world: World) -> None:
    lines = ["Experience", "Data Engineer, Example Retail, Jun 2021 - Jan 2020"]
    with signed_in_client(f"ravi.{uuid7().hex[-8:]}@example.com") as client:
        made = client.post(
            "/api/v1/resumes",
            files={"file": ("resume.pdf", pdf_with_lines(*lines), "application/pdf")},
        )
        assert made.status_code == 201, made.text
        answer = client.get("/api/v1/resumes/date-checks")
    assert answer.status_code == 200, answer.text
    assert [c["kind"] for c in answer.json()["items"]] == ["end_before_start"]


def test_co_parse_04_a_month_above_12_is_read_as_no_month_never_a_crash() -> None:
    lines = ["Experience", "Data Engineer, Example Corp, 01/2022 - 13/2020"]
    assert kinds(lines) == ["end_before_start", "no_month"]


def test_co_parse_04_education_and_certificates_are_not_jobs() -> None:
    lines = [
        "Experience",
        "Data Engineer, Example Retail, Mar 2022 - Present",
        "Education",
        "MS Computer Science, Example University, 2016 - 2018",
        "BS Computer Science, Example College, 2010 - 2014",
        "Certifications",
        "AWS Certified Developer, 2021",
    ]
    assert kinds(lines) == []


def test_co_parse_04_an_offer_starting_later_is_only_future() -> None:
    lines = ["Experience", "Data Engineer, Example Retail, Jan 2027 - Present"]
    assert kinds(lines) == ["future"]


def test_co_parse_04_till_date_means_present_and_a_repeated_job_does_not_overlap_itself() -> None:
    lines = [
        "Experience",
        "Data Engineer, Example Retail, Jan 2021 - Till date",
        "Data Engineer, Example Retail, Jan 2021 - Till date",
    ]
    assert kinds(lines) == []


def test_co_parse_04_many_jobs_give_at_most_max_notes_and_the_rest_is_counted() -> None:
    jobs = [f"Engineer {n}, Example Corp {n}, Jan 2020 - Dec 2021" for n in range(40)]
    found = checked(["Experience", *jobs], TODAY)
    assert len(found.items) == MAX_NOTES
    assert found.more > 0


def test_co_parse_04_date_checks_need_a_session_and_are_the_persons_own(world: World) -> None:
    with signed_in_client(f"meera.{uuid7().hex[-8:]}@example.com") as other:
        answer = other.get("/api/v1/resumes/date-checks")
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"items": [], "more": 0}  # no upload of her own: nothing of anyone else
    with signed_in_client(f"ravi.{uuid7().hex[-8:]}@example.com") as client:
        client.cookies.clear()
        signed_out = client.get("/api/v1/resumes/date-checks")
    assert signed_out.status_code == 401


def test_co_parse_04_notes_follow_the_resume_order() -> None:
    """Engineer 0..39 all overlap: the first notes pair the first jobs, never "Co 0 & Co 10"."""
    jobs = [f"Engineer {n}, Example Corp {n}, Jan 2020 - Dec 2021" for n in range(40)]
    found = checked(["Experience", *jobs], TODAY)
    firsts = [c.lines for c in found.items[:3]]
    assert firsts == [[2, 3], [2, 4], [2, 5]]
