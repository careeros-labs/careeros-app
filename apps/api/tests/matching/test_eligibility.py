"""Eligibility: the person's own work status against what the posting says.
Ported from the old CareerOS tests/jobs/test_work_status_rules.py and
test_work_status_review_fixes.py (table and verdict cases). Fictional people only."""

from typing import Any

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs.work_authorization import work_authorization
from careeros_api.matching import score
from careeros_api.matching.eligibility import eligibility, rules
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

STATUSES = ("citizen", "green_card", "h1b", "opt", "stem_opt", "h4_ead", "other")
TYPES = ("fulltime", "w2", "c2c", "1099", "c2h")


def cell(status: str, kind: str) -> str:
    verdict: str = rules()["rules"][status][kind]["verdict"]
    return verdict


def job(*terms: str, kinds: tuple[str, ...] = (), text: str = "") -> dict[str, Any]:
    """A job's facts as fit gets them: tax terms and employment types (None = not stated) and the
    work-authorization facts read from the posting text."""
    return {
        "tax_terms": {"value": list(terms) or None},
        "employment_type": {"value": list(kinds) or None},
        "work_authorization": work_authorization(text),
    }


# --- The table (old Table tests) ---


def test_every_cell_has_a_verdict_reason_and_source_and_the_table_is_dated() -> None:
    table = rules()
    assert "not legal advice" in table["_about"]
    assert table["checked"] == "2026-12-07"
    for status in STATUSES:
        for kind in TYPES:
            entry = table["rules"][status][kind]
            assert entry["verdict"] in ("allowed", "not_allowed", "check"), (status, kind)
            assert entry["reason"], (status, kind)
            assert entry["source"], (status, kind)


def test_stem_opt_c2c_and_1099_are_not_allowed_full_time_is() -> None:
    assert cell("stem_opt", "c2c") == cell("stem_opt", "1099") == "not_allowed"
    assert "E-Verify" in rules()["rules"]["stem_opt"]["c2c"]["reason"]
    assert cell("stem_opt", "fulltime") == "allowed"


def test_opt_c2c_and_1099_are_check() -> None:
    assert (cell("opt", "c2c"), cell("opt", "1099"), cell("opt", "fulltime")) == (
        "check",
        "check",
        "allowed",
    )


def test_citizen_and_green_card_are_allowed_every_job_type() -> None:
    for status in ("citizen", "green_card"):
        assert {cell(status, kind) for kind in TYPES} == {"allowed"}


def test_h1b_c2c_is_check_through_a_petitioning_company_and_1099_is_not_allowed() -> None:
    assert (cell("h1b", "c2c"), cell("h1b", "1099"), cell("h1b", "w2")) == (
        "check",
        "not_allowed",
        "check",
    )
    reason = rules()["rules"]["h1b"]["c2c"]["reason"]
    assert "petition" in reason
    assert "company you control" in reason


def test_other_is_check_everywhere() -> None:
    assert {cell("other", kind) for kind in TYPES} == {"check"}


# --- Verdicts (old Detect.test_verdict and review finding 4) ---


@pytest.mark.parametrize(
    ("status", "facts", "expected"),
    [
        (None, job("c2c"), "check"),  # unknown status: never guessed
        ("stem_opt", job("c2c"), "miss"),
        ("opt", job("c2c"), "check"),
        ("citizen", job("c2c"), "match"),
        ("stem_opt", job("w2", "c2c"), "check"),  # one type still possible
        ("stem_opt", job(), "check"),  # job type not stated
        ("stem_opt", job("c2c", kinds=("full_time",)), "check"),  # a mix is check, never match
        ("stem_opt", job("w2_only", kinds=("full_time",)), "check"),
        ("opt", job("c2c", "w2"), "check"),
        ("stem_opt", job(kinds=("full_time",)), "match"),
        ("h1b", job("c2c"), "check"),
        ("h1b", job("1099"), "miss"),
        ("h4_ead", job("c2c"), "match"),
        ("other", job("w2"), "check"),
    ],
)
def test_work_status_against_the_job_type(
    status: str | None, facts: dict[str, Any], expected: str
) -> None:
    assert eligibility(status, facts).status == expected


def test_unknown_status_asks_for_it_and_never_misses() -> None:
    part = eligibility(None, job("c2c", text="US citizens only."))
    assert part.status == "check"
    assert part.reason == "Add your work status to see if you can take this job."


# --- The owner-like cases: Ravi, a green card holder looking for C2C/W2 contracts ---


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Must be a US citizen.", "miss"),
        ("US citizens only.", "miss"),
        ("USC/GC only.", "match"),
        ("USC or GC.", "match"),
        ("GC holders welcome.", "match"),
        ("No sponsorship available.", "match"),
        ("We cannot provide visa sponsorship now or in the future.", "match"),
        ("U.S. persons only (ITAR).", "match"),
        ("Python and AWS.", "match"),
    ],
)
def test_green_card_on_a_c2c_or_w2_job(text: str, expected: str) -> None:
    assert eligibility("green_card", job("c2c", "w2", text=text)).status == expected


def test_a_citizens_only_job_quotes_the_posting() -> None:
    part = eligibility("green_card", job("c2c", text="Remote role. US citizens only."))
    assert part.status == "miss"
    assert "“US citizens only”" in part.reason
    assert "Green card" in part.reason


@pytest.mark.parametrize(
    "text", ["Active Secret clearance required.", "Must be able to obtain a security clearance."]
)
def test_a_required_clearance_is_check_for_a_green_card(text: str) -> None:
    part = eligibility("green_card", job("w2", text=text))
    assert part.status == "check"
    assert part.reason.startswith("Needs a security clearance you may not have")


def test_a_preferred_clearance_does_not_matter() -> None:
    part = eligibility("green_card", job("w2", text="Secret clearance preferred."))
    assert part.status == "match"


def test_unknown_citizenship_and_unknown_tax_terms_is_check() -> None:
    part = eligibility("green_card", job(text="Python and AWS."))
    assert part.status == "check"


@pytest.mark.parametrize("status", ["opt", "stem_opt"])
def test_no_sponsorship_is_check_for_statuses_that_need_it_later(status: str) -> None:
    # They can start now (the person decides); a visa holder is never told "yes" here.
    facts = job(kinds=("full_time",), text="No sponsorship now or in the future.")
    part = eligibility(status, facts)
    assert part.status == "check"
    assert "sponsor" in part.reason


def test_co_fit_01_a_refused_sponsorship_closes_the_job_to_an_h1b_in_the_postings_words() -> None:
    # An H-1B can only move if the new employer files for them; the posting says it will not.
    facts = job(kinds=("full_time",), text="No sponsorship now or in the future.")
    part = eligibility("h1b", facts)
    assert part.status == "miss"
    assert "“No sponsorship now or in the future”" in part.reason
    assert "transfer petition" in part.reason


@pytest.mark.parametrize(
    ("status", "text", "expected"),
    [
        ("citizen", "US citizens only.", "match"),
        ("h4_ead", "USC/GC only.", "miss"),
        ("stem_opt", "Must be a US citizen.", "miss"),
        ("other", "US citizens only.", "check"),  # "other" may still qualify: ask, never refuse
        ("h4_ead", "U.S. persons only.", "check"),  # refugees and asylees are U.S. persons too
        ("green_card", "U.S. persons only.", "match"),
        ("h4_ead", "This role involves ITAR controlled data.", "check"),
        ("green_card", "This role involves ITAR controlled data.", "match"),
    ],
)
def test_citizenship_limits_and_export_control(status: str, text: str, expected: str) -> None:
    assert eligibility(status, job("c2c", text=text)).status == expected


def test_stem_opt_on_a_c2c_only_job_is_a_miss_with_the_reason() -> None:
    part = eligibility("stem_opt", job("c2c"))
    assert part.status == "miss"
    assert "E-Verify" in part.reason


def test_stored_unknown_and_api_null_read_the_same() -> None:
    stored = job("c2c", text="Python.")
    api = stored | {
        "work_authorization": {k: {"value": None} for k in stored["work_authorization"]}
    }
    assert eligibility("green_card", stored) == eligibility("green_card", api)


# --- Fit ---

RAVI: dict[str, Any] = {
    "titles": ["Python Developer"],
    "skills": ["Python", "AWS"],
    "employment_types": ["contract"],
    "tax_terms": ["c2c", "w2"],
    "workplace": "remote_preferred",
    "work_status": "green_card",
}


def fit(prefs: dict[str, Any], text: str, *terms: str) -> dict[str, Any]:
    facts = job(*terms, kinds=("contract",), text=text) | {"workplace": "remote"}
    result = score(prefs, "Senior Python Developer", f"Python and AWS. {text}", facts)
    return {"score": result.score, "parts": {p.name: p for p in result.parts}}


def test_fit_caps_a_job_the_person_cannot_take() -> None:
    free = fit(RAVI, "No sponsorship.", "c2c")
    blocked = fit(RAVI, "US citizens only.", "c2c")
    assert free["parts"]["eligibility"].status == "match"
    assert free["score"] > 40
    assert blocked["score"] == 40
    assert blocked["parts"]["eligibility"].status == "miss"
    assert blocked["parts"]["eligibility"].reason.startswith("Capped at 40: The posting")


def test_fit_usc_gc_is_a_match_and_unknowns_are_check() -> None:
    assert fit(RAVI, "USC/GC only.", "c2c")["parts"]["eligibility"].status == "match"
    unknown = fit(RAVI, "Python.")["parts"]["eligibility"]
    assert unknown.status == "check"


def test_fit_stem_opt_on_c2c_only_is_capped() -> None:
    meera = RAVI | {"work_status": "stem_opt"}
    result = fit(meera, "C2C only.", "c2c")
    assert result["score"] == 40
    assert result["parts"]["eligibility"].status == "miss"


def test_fit_without_a_work_status_is_check_and_never_capped() -> None:
    lina = {k: v for k, v in RAVI.items() if k != "work_status"}
    result = fit(lina, "US citizens only.", "c2c")
    assert result["parts"]["eligibility"].status == "check"
    assert result["score"] > 40


def test_fit_caps_once_when_two_parts_block() -> None:
    sam = RAVI | {"employment_types": ["full_time"]}
    result = fit(sam, "US citizens only.", "c2c")
    capped = [p for p in result["parts"].values() if p.reason.startswith("Capped at 40")]
    assert [p.name for p in capped] == ["eligibility"]
    assert result["score"] == 40


@pytest.mark.anyio
async def test_job_cards_read_the_postings_citizenship_limit(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool, java_text="Spring Boot. C2C or W2. US citizens only.")
    with signed_in_client("ravi@example.com") as client:
        profile = client.post("/api/v1/profiles", json={"name": "Java"}).json()
        saved = client.put(
            f"/api/v1/profiles/{profile['id']}/preferences",
            json={
                "titles": ["Java Developer"],
                "work_status": "green_card",
                "work_status_consent": True,
            },
        )
        cards = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
    assert saved.json()["work_status"] == "green_card"
    java = next(card for card in cards if card["title"].startswith("Java Developer"))
    assert java["open_to_you"]["state"] == "not_open"
    assert "US citizens only" in java["open_to_you"]["reason"]
    by_fact = {reason["fact"]: reason for reason in java["fit"]["reasons"]}
    assert by_fact["eligibility"]["status"] == "miss"
    assert "US citizens only" in by_fact["eligibility"]["text"]
    assert java["fit"]["score"] <= 40


@pytest.mark.parametrize(
    ("status", "start"),
    [
        ("opt", "You can work now on F-1 OPT, but the posting says"),
        ("stem_opt", "You can work now on F-1 STEM OPT, but the posting says"),
    ],
)
def test_co_tax_02_no_sponsorship_reason_says_why_it_is_a_check(status: str, start: str) -> None:
    facts = {"work_authorization": work_authorization("No sponsorship now or in the future.")}
    result = eligibility(status, facts)
    assert result.status == "check"
    assert result.reason.startswith(start)


def test_co_tax_02_unclear_sponsorship_stays_a_check_for_an_h1b() -> None:
    said = "We do not sponsor visas. H-1B transfers welcome."
    result = eligibility("h1b", {"work_authorization": work_authorization(said)})
    assert result.status == "check"
    assert "transfer petition" in result.reason
