"""The sorting measure on a fictional inbox: vendor requirements written in the usual subject
layouts, consultant hotlists, newsletters and normal job mail. What is kept follows the sync's
rule: mail that holds a job, or mail the rules sort as job mail that is not a hotlist."""

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from careeros_api import mailjobs, mailrules
from careeros_api.mail import signals, sync
from tests.mailrules.cases import message

MAILS: list[dict[str, Any]] = json.loads(
    (Path(__file__).parent.parent / "fixtures" / "mail_sorting.json").read_text()
)["mails"]


def _as_job_mail(case: dict[str, Any]) -> mailjobs.Message:
    m = message(case)
    assert m.date is not None
    return mailjobs.Message(m.sender, m.subject, m.date, m.text, m.html)


def _kept(case: dict[str, Any]) -> tuple[bool, str]:
    category = signals.read(message(case)).category
    jobs = sync.jobs_in(_as_job_mail(case), category)
    hotlist = mailjobs.is_hotlist(_as_job_mail(case))
    return bool(jobs) or (category != "unknown" and not hotlist), category


def _named(cases: list[dict[str, Any]]) -> pytest.MarkDecorator:
    return pytest.mark.parametrize("case", cases, ids=[c["name"] for c in cases])


def test_e2_e6_the_set_is_large_and_covers_every_kind() -> None:
    wants = Counter(c["want"] for c in MAILS)
    assert len(MAILS) >= 60
    assert wants["vendor_requirement"] >= 20
    assert wants["hotlist"] >= 5
    assert wants["unknown"] >= 10
    assert {"recruiter_outreach", "interview", "rejection"} <= set(wants)


def test_e2_e6_precision_per_category_and_unknown_share() -> None:
    predicted, correct = Counter[str](), Counter[str]()
    kept, unknown_kept = 0, 0
    for case in MAILS:
        got = mailrules.classify(message(case)).category
        predicted[got] += 1
        correct[got] += got == case["want"]
        keep, category = _kept(case)
        kept += keep
        unknown_kept += keep and category == "unknown"
    precision = {label: round(correct[label] / predicted[label], 2) for label in predicted}
    share = unknown_kept / kept if kept else None
    print(f"{len(MAILS)} mails, precision {precision}, kept {kept}, unknown share {share}")  # noqa: T201
    assert all(p >= 0.95 for p in precision.values()), precision
    vendor = [c for c in MAILS if c["want"] == "vendor_requirement"]
    assert all(_kept(c) == (True, "recruiter_outreach") for c in vendor)


@_named([c for c in MAILS if c["want"] == "vendor_requirement"])
def test_e2_e6_vendor_subject_layouts_are_sorted_and_give_the_job(case: dict[str, Any]) -> None:
    assert mailrules.classify(message(case)).category == "vendor_requirement"
    assert signals.read(message(case)).category == "recruiter_outreach"
    assert mailjobs.might_hold_jobs(case["from"], case["subject"])
    assert mailrules.worth_reading(case["from"], case["subject"])
    jobs = mailjobs.jobs_from_mail(_as_job_mail(case))
    assert [j.job.title for j in jobs] == [case["title"]]
    assert _kept(case)[0]


@_named([c for c in MAILS if not c["keep"]])
def test_e2_e6_hotlists_and_newsletters_are_not_kept(case: dict[str, Any]) -> None:
    assert mailrules.classify(message(case)).category == case["want"]
    assert mailjobs.jobs_from_mail(_as_job_mail(case)) == []
    assert not _kept(case)[0]


@_named([c for c in MAILS if c["keep"]])
def test_e2_e6_job_mail_is_kept(case: dict[str, Any]) -> None:
    assert _kept(case)[0]


@_named([c for c in MAILS if c["want"] in {"interview", "rejection", "confirmation", "offer"}])
def test_e2_e6_interview_and_rejection_mail_is_never_a_vendor_requirement(
    case: dict[str, Any],
) -> None:
    assert mailrules.classify(message(case)).category == case["want"]
