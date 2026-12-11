"""CO-FND-10: what the posting says about the opening itself (Ontario 2026 job-posting rules): is
it a real vacancy, when they expect to hire, does AI screen applications, and where the job is.
Nothing said means unknown, never a guess. Fictional postings only."""

from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.posting_notices import posting_notices
from careeros_api.jobs.schemas import RawJob
from careeros_api.jobs.service import _posting_notices


def _value(fact: str, text: str, locations: tuple[str, ...] = ()) -> str | None:
    value = posting_notices(text, locations)[fact]["value"]
    return None if value == "unknown" else value


def test_co_fnd_10_vacancy_status() -> None:
    assert _value("vacancy_status", "This is an existing vacancy on our team.") == "current"
    assert _value("vacancy_status", "This posting is for a current vacancy.") == "current"
    assert _value("vacancy_status", "Join our talent pool for future openings.") == "pipeline_only"
    assert _value("vacancy_status", "Python developer, remote.") is None
    # "No current vacancy" is not a vacancy.
    assert _value("vacancy_status", "There is no current vacancy.") is None


def test_co_fnd_10_expected_hire_by_reads_the_closing_date() -> None:
    assert _value("expected_hire_by", "Applications close on January 15, 2027.") == "2027-01-15"
    assert _value("expected_hire_by", "Closing date: 2027-02-01. Apply now.") == "2027-02-01"
    assert _value("expected_hire_by", "Apply by 3 March 2027.") == "2027-03-03"
    assert _value("expected_hire_by", "We expect to fill this role by March 31, 2027.") == (
        "2027-03-31"
    )
    assert _value("expected_hire_by", "Closing date: soon.") is None
    assert _value("expected_hire_by", "Closing date: February 30, 2027.") is None  # no such day


def test_co_fnd_10_ai_use_keeps_the_notice_text() -> None:
    notice = "We use artificial intelligence to screen applications."
    fact = posting_notices(f"Great team. {notice} Apply today.", ())["ai_used_disclosed"]
    assert fact["value"] == "disclosed"
    assert fact["quote"] == notice
    assert _value("ai_used_disclosed", "AI tools may be used to assess candidates.") == "disclosed"
    # AI as the work, not as the screening, says nothing.
    assert _value("ai_used_disclosed", "You will build AI models for our customers.") is None
    assert _value("ai_used_disclosed", "We do not use AI to screen applications.") is None
    # The job's own duties or skills, not this hiring (review of c75b099e).
    duty = "You will build AI models that rank candidates for our recruiting clients."
    assert _value("ai_used_disclosed", duty) is None
    skill = "Experience with AI tools that review resumes is a plus."
    assert _value("ai_used_disclosed", skill) is None
    assert _value("ai_used_disclosed", "AI tools that screen resumes are our product.") is None
    # AI the company sells to its clients is the product, not this hiring (review of 48198a66).
    sold = "We build AI software that our clients use to rank candidates."
    assert _value("ai_used_disclosed", sold) is None
    assert _value("ai_used_disclosed", "Our customers use AI to screen applicants.") is None


def test_co_fnd_10_jurisdiction_from_the_location() -> None:
    assert _value("jurisdiction", "", ("Toronto, Ontario, Canada",)) == "Ontario, Canada"
    assert _value("jurisdiction", "", ("Ottawa, ON",)) == "Ontario, Canada"
    assert _value("jurisdiction", "", ("Austin, TX",)) is None
    assert _value("jurisdiction", "", ("Toronto, ON", "Austin, TX")) is None  # two places
    assert _value("jurisdiction", "Ontario, California is sunny.", ()) is None  # text alone


def test_co_fnd_10_facts_and_the_api_read() -> None:
    job = RawJob(
        source_job_id="n1",
        title="Python Developer",
        url="https://example.test/n1",
        text="This is an existing vacancy. Applications close on January 15, 2027. "
        "We use AI to screen applications.",
        locations=("Toronto, Ontario",),
    )
    out = _posting_notices(to_facts(job))
    assert out.vacancy_status.value == "current"
    assert out.expected_hire_by.value == "2027-01-15"
    assert out.ai_used_disclosed.value == "disclosed"
    assert out.ai_used_disclosed.quote == "We use AI to screen applications."
    assert out.jurisdiction.value == "Ontario, Canada"
    # Old stored jobs (no keys) and values this API does not know read as null.
    empty = _posting_notices({"vacancy_status": {"value": "maybe"}})
    assert empty.vacancy_status.value is None
    assert empty.expected_hire_by.value is None
