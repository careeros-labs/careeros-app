"""Who may be hired, read from the posting: citizenship, sponsorship, clearance, export control.
The sentences and their expected answers come from the old CareerOS tests."""

import json
import time
from pathlib import Path
from typing import Any

import pytest

from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.schemas import RawJob
from careeros_api.jobs.service import _work_authorization
from careeros_api.jobs.work_authorization import work_authorization

BASE = "Full-time. Fully remote. Python. "


def _value(text: str, fact: str) -> str | None:
    value = work_authorization(text)[fact]["value"]
    return None if value == "unknown" else value


NO_SPONSOR = [
    "We do not offer H-1B sponsorship for this role.",
    "No H-1B sponsorship.",
    "We are unable to provide H-1B sponsorship.",
    "We won't be able to sponsor visas for this position.",
    "This role does not qualify for sponsorship.",
    "Sponsorship is unavailable for this role.",
    "Must be legally authorized to work in the U.S. without employer sponsorship.",
    "Applicants must be able to work without current or future visa sponsorship.",
    "This role is not eligible for immigration sponsorship.",
    "Sponsorship: Not offered",
    "Sponsorship: Not offered.",
    "The company will not sponsor applicants for work visas.",
    "We are not sponsoring H1B visas at this time.",
    "We cannot sponsor or transfer H-1B visas.",
    "H-1B sponsorship is not available for this position.",
    "Visa sponsorship will not be provided.",
    "Employment visa sponsorship is not offered.",
    "We do not provide immigration sponsorship.",
    "This position is not eligible for visa sponsorship now or in the future.",
    "Candidates must be authorized to work in the US without the need for current or future "
    "sponsorship.",
    "No visa sponsorship available.",
    "We are unable to sponsor employment visas.",
    "Acme does not sponsor work visas for this role.",
    "We will not be sponsoring visas for this role.",
    "Unfortunately we can't sponsor visas.",
    "Visa sponsorship: No.",
    "We're not able to offer visa sponsorship.",
    "This position does not offer sponsorship.",
    "Not open to visa sponsorship.",
    "We are not in a position to offer sponsorship.",
    "The role is ineligible for sponsorship.",
    "Visa sponsorship is unavailable.",
    "Company won't sponsor.",
    "Employer sponsorship is not available.",
    "Must be able to work in the US without requiring sponsorship.",
    "We don't offer any visa sponsorship for this team.",
    "Sponsorship - none",
    "We are not able to sponsor visas.",
    "Full-time. We will not sponsor visas now or in the future.",
    "C2C only. No sponsorship.",
    "No sponsorship.",
    "Candidates must not require sponsorship now or in the future.",
    "Full-time. Fully remote. Python. We do not sponsor visas.",
]

SPONSORSHIP = {
    "We sponsor visas.": "offered",
    "Sponsorship available.": "offered",
    "We will sponsor H-1B visas for the right candidate.": "offered",
    "No sponsorship needed for US citizens.": None,
    "Visa sponsorship is not required to apply.": None,
    "No sponsorship is needed for green card holders.": None,
    "Not sure about sponsorship? Ask your recruiter.": None,
    "We are not able to answer questions about sponsorship by email.": None,
    "There is no cap on H-1B sponsorship for this team; we sponsor H-1B.": "offered",
    "We sponsor our local food bank.": None,
    "We value curiosity and teamwork.": None,
    "We cannot sponsor now, but we will sponsor H-1B in the future for strong performers.": (
        "unclear"
    ),
    "Must be authorized to work in the US today; we will sponsor H-1B in the future.": "offered",
    "H-1B transfers welcome; we will sponsor future green cards.": "offered",
    "We sponsor H-1B for most roles. Candidates must be authorized to work in the US without "
    "sponsorship.": "unclear",
    "Visa sponsorship available. We are unable to provide H-1B sponsorship for this team.": (
        "unclear"
    ),
    "Visa sponsorship is available. We are unable to sponsor visas for this team.": "unclear",
    "Visa sponsorship available. Not eligible for sponsorship.": "unclear",
    "Visa sponsorship available. Must be authorized to work without the need for sponsorship.": (
        "unclear"
    ),
    "We sponsor H-1B visas for most roles. This role is not eligible for visa sponsorship.": (
        "unclear"
    ),
}

CLEARANCE = {
    "Must hold an active TS/SCI clearance.": "required",
    "Active TS/SCI clearance required, polygraph preferred.": "required",
    "Polygraph preferred, active TS/SCI clearance required.": "required",
    "Must hold an active Secret clearance and AWS experience is preferred.": "required",
    "Experience with Kafka preferred, active Secret clearance required.": "required",
    "Active Secret clearance is a must, TS/SCI a plus.": "required",
    "Must be able to obtain a Secret clearance; Top Secret preferred.": "required",
    # One item with its add-on: the "preferred" is about the whole thing.
    "Active TS/SCI with polygraph preferred.": "preferred",
    "Requires a Top Secret clearance, though a CI poly is nice to have.": "required",
    "You will need a Public Trust clearance (AWS certification is a bonus).": "required",
    "Secret clearance (required), Python 3 desired.": "required",
    "Must be a US citizen and able to obtain a Secret clearance; Go is a plus.": "required",
    "TS/SCI clearance required; candidates with a full-scope polygraph are preferred.": "required",
    "DoD Secret clearance is mandatory, Terraform experience is an advantage.": "required",
    "Security clearance required while Kubernetes skills are desirable.": "required",
    "Active Secret clearance required, CompTIA Security+ preferred, AWS a plus.": "required",
    "A Secret clearance is preferred.": "preferred",
    "A Secret clearance is a plus.": "preferred",
    "Security clearance preferred but not required.": "preferred",
    "Secret clearance is a plus but is not required.": "preferred",
    "TS/SCI clearance is not required, but preferred.": "preferred",
    "Secret clearance and polygraph are preferred.": "preferred",
    "Candidates with an active Secret clearance are preferred.": "preferred",
    "Preferred qualifications: TS/SCI clearance, AWS certification.": "preferred",
    "Secret clearance (preferred).": "preferred",
    "No security clearance is needed for this job.": None,
    "No clearance required, AWS preferred.": None,
    # A dash clause counts for the clearance only when it starts with a level word.
    "Active Secret clearance - Python and AWS experience preferred.": "required",
    "TS/SCI clearance - Python preferred.": "required",
    "Secret clearance - Python preferred, TS/SCI a plus.": "required",
    "Secret clearance - nice to have.": "preferred",
    "Secret clearance - not required.": None,
    "Secret clearance - US citizenship required.": "required",
    "Secret clearance - desired - TS/SCI required.": "required",
    "Secret clearance - preferred.": "preferred",
    "TS/SCI clearance \N{EN DASH} a plus.": "preferred",
    "Active Secret clearance - mandatory for this role.": "required",
    "Secret clearance - required, AWS - preferred.": "required",
    # A later "required" with no clearance word of its own is about the same clearance.
    "Secret clearance - preferred, required within 90 days.": "required",
    "Secret clearance - preferred but must be able to obtain.": "required",
    "Secret clearance - preferred - required after 6 months.": "required",
    "Must hold an active Secret clearance.": "required",
    "We value curiosity and teamwork.": None,
}

CITIZENSHIP = {
    "Candidates must be U.S. persons under export rules.": "us_person",
    "Visa: USC, GC, H4 EAD, TN all fine": None,
    "Visa: GC/USC only": "usc_gc",
    "If you are not a U.S. person, an export license may be needed.": None,
}

EXPORT = {
    "Work may involve ITAR export-controlled data.": "mentioned",
    "We do not work on ITAR projects.": None,
    "We value curiosity and teamwork.": None,
}


@pytest.mark.parametrize("words", NO_SPONSOR)
def test_co_srch_02_no_sponsorship_wordings_are_not_offered_with_the_quote(words: str) -> None:
    fact = work_authorization(BASE + words)["sponsorship"]
    assert fact["value"] == "not_offered"
    assert fact["quote"] in BASE + words
    assert "sponsor" in fact["quote"].lower()
    assert (fact["source"], fact["confidence"]) == ("rules", 0.9)


@pytest.mark.parametrize(("words", "want"), SPONSORSHIP.items())
def test_co_srch_02_offers_and_neutral_wordings_are_never_a_refusal(
    words: str, want: str | None
) -> None:
    assert _value(BASE + words, "sponsorship") == want


def test_co_srch_02_both_said_is_unclear_and_quotes_both() -> None:
    fact = work_authorization(
        "Visa sponsorship is available. We are unable to sponsor visas for this team."
    )["sponsorship"]
    assert fact["value"] == "unclear"
    assert fact["quote"] == (
        "Visa sponsorship is available … We are unable to sponsor visas for this team"
    )


@pytest.mark.parametrize(("words", "want"), CLEARANCE.items())
def test_clearance_required_for_the_clearance_wins_over_preferred_for_another_item(
    words: str, want: str | None
) -> None:
    assert _value(words, "clearance") == want


@pytest.mark.parametrize(("words", "want"), CITIZENSHIP.items())
def test_co_legal_02_us_persons_and_vendor_lists(words: str, want: str | None) -> None:
    assert _value(words, "citizenship") == want


@pytest.mark.parametrize(("words", "want"), EXPORT.items())
def test_export_control_is_mentioned_with_its_sentence(words: str, want: str | None) -> None:
    fact = work_authorization(BASE + words)["export_control"]
    assert (fact["value"] if want else fact) == (want or {"value": "unknown"})
    if want:
        assert fact["quote"] == words.removesuffix(".")


def test_nothing_said_is_unknown_for_all_four() -> None:
    assert work_authorization(BASE) == {
        "citizenship": {"value": "unknown"},
        "sponsorship": {"value": "unknown"},
        "clearance": {"value": "unknown"},
        "export_control": {"value": "unknown"},
    }


def test_job_facts_and_job_detail_carry_the_four_answers() -> None:
    text = "Visa: GC/USC only"
    facts = to_facts(RawJob(source_job_id="1", title="Dev", url="https://e.x", text=text))
    assert facts["citizenship"] == {
        "value": "usc_gc",
        "quote": text,
        "source": "rules",
        "confidence": 0.9,
    }
    assert facts["sponsorship"] == {"value": "unknown"}
    # A value this API version does not know reads as null, like "unknown".
    shown = _work_authorization(facts | {"clearance": {"value": "maybe", "quote": "x"}})
    assert (shown.citizenship.value, shown.citizenship.quote) == ("usc_gc", text)
    assert shown.sponsorship.value is None
    assert shown.clearance.value is None
    assert shown.note == "General information from the posting text, not legal advice."


HOSTILE = [
    "a " * 100_000,
    "no " * 50_000,
    "usc/" * 50_000,
    "usc, gc " * 25_000,
    "GC/USC x H1B " * 15_000,
    "only " + "usc or " * 28_000,
    "no clearance, " * 14_000,
    "secret clearance - " * 10_000,
    "Preferred: " * 18_000,
    "no itar " * 25_000,
    "not sponsor " * 16_000,
    "no visa work " * 15_000,
    "sponsorship " + " " * 200_000 + "x",
    "must be a " + " " * 200_000,
    "\n" * 200_000,
    "." * 200_000,
]


@pytest.mark.parametrize("text", HOSTILE, ids=lambda t: repr(t[:16]))
def test_long_hostile_text_is_read_in_well_under_a_second(text: str) -> None:
    # CPU time, not wall time: a busy machine must not fail this; slow backtracking still does.
    started = time.process_time()
    work_authorization(text)
    assert time.process_time() - started < 0.5


# Gold set: 145 fictional postings with hand labels from the old app.
POSTINGS: list[dict[str, Any]] = json.loads(
    (Path(__file__).parent.parent / "fixtures" / "job_texts.json").read_text()
)["postings"]
# Label words in the gold file -> our values.
_SPONSOR_LABEL = {"offered": "offered", "not offered": "not_offered", "unclear": "unclear"}


def _read(posting: dict[str, Any]) -> dict[str, Any]:
    return work_authorization("\n".join(posting["description"]))


def test_co_legal_02_gold_set_never_reads_a_citizenship_limit_that_is_not_there() -> None:
    wrong = [
        p["id"]
        for p in POSTINGS
        if p["labels"]["citizenship"] is None and _read(p)["citizenship"]["value"] != "unknown"
    ]
    assert wrong == []


def test_co_legal_02_gold_set_citizenship_kinds() -> None:
    labelled = [p for p in POSTINGS if p["labels"]["citizenship"] not in (None, "either")]
    right = [
        p["id"] for p in labelled if _read(p)["citizenship"]["value"] == p["labels"]["citizenship"]
    ]
    assert len(right) / len(labelled) >= 0.95


def test_co_srch_02_gold_set_sponsorship() -> None:
    said_no = right_no = 0
    wrong = []
    for p in POSTINGS:
        got = _read(p)["sponsorship"]["value"]
        want = _SPONSOR_LABEL.get(p["labels"]["sponsorship"], "unknown")
        said_no += got == "not_offered"
        right_no += got == want == "not_offered"
        if got != want:
            wrong.append((p["id"], want, got))
    assert said_no > 0
    assert right_no / said_no >= 0.95
    assert len(wrong) / len(POSTINGS) <= 0.05, wrong


def test_gold_set_clearance_and_export_labels() -> None:
    checked = 0
    for p in POSTINGS:
        want = p["labels"].get("t99") or {}
        got = _read(p)
        if "clearance" in want:
            checked += 1
            assert got["clearance"]["value"] == want["clearance"], p["id"]
        if want.get("export"):
            checked += 1
            assert got["export_control"]["value"] == "mentioned", p["id"]
    assert checked == 5


@pytest.mark.parametrize(
    ("text", "value"),
    [
        # A transfer with no visa word is not about visas (review, 10 Dec 2026).
        ("Internal transfers welcome.", "unknown"),
        ("We cannot sponsor. Data transfers welcome.", "not_offered"),
        ("No sponsorship; H1B transfers only.", "unclear"),
        ("Sponsorship not available except for H-1B transfers.", "unclear"),
        ("We do not sponsor, but can transfer H-1B.", "unclear"),
    ],
)
def test_co_srch_02_a_transfer_counts_only_with_a_visa_word(text: str, value: str) -> None:
    assert work_authorization(text)["sponsorship"]["value"] == value
