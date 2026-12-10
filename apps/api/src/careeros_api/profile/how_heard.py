"""CO-ANS-07: "How did you hear about us?" answered from the job's real source in CareerOS.

The source is where the person met the job: a job site's alert mail, a vendor's requirement mail,
a job board's feed (a public job under another company's board), or the company's own job board.
A bare "website" is never enough: "Job board website" is not the company's site. Never
"Referral": a referral would have to be recorded first (CO-CON-05), and none can be yet. A choice
field gets the one option that names that source; no option, or two, means the person picks.
Nothing is invented.
"""

import re
from typing import Literal

from careeros_api.profile.schemas import CHOICE_FIELDS, FormQuestion, MatchItem

Kind = Literal["company_site", "job_board", "vendor_mail"]
Source = tuple[Kind, str | None]  # (kind, the mail's sender name)

BOARDS = ("LinkedIn", "Indeed", "Dice", "ZipRecruiter", "Glassdoor", "Monster")
_PLAIN: dict[Kind, tuple[str, tuple[str, ...]]] = {
    "company_site": (
        "Company website",
        (
            "company website",
            "company site",
            "career site",
            "careers site",
            "careers page",
            "career page",
            "company careers",
            "employer website",
        ),
    ),
    "job_board": ("Job board", ("job board", "online job board", "job site", "job posting site")),
    "vendor_mail": (
        "Recruiter",
        (
            "recruiter",
            "recruiting agency",
            "staffing agency",
            "staffing firm",
            "agency",
            "third party recruiter",
        ),
    ),
}


def _clean(text: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.casefold()).split())


def _words(source: Source) -> tuple[str, tuple[str, ...]]:
    kind, sender = source
    if kind == "job_board" and sender:
        board = next((b for b in BOARDS if _clean(b) in _clean(sender).split()), None)
        if board:
            return board, (_clean(board),)
    return _PLAIN[kind]


def fill(source: Source | None, question: FormQuestion) -> MatchItem:
    item = MatchItem(key="how_heard", status="needs_answer", value=None, legal=False, reason=None)
    if source is None:
        return item.model_copy(update={"reason": "never_filled"})
    plain, names = _words(source)
    if not question.options and question.field_type not in CHOICE_FIELDS:
        return item.model_copy(update={"status": "filled", "value": plain})
    found = [
        option
        for option in question.options
        if any(f" {name} " in f" {_clean(option)} " for name in names)
    ]
    if len(found) != 1:
        return item.model_copy(update={"reason": "no_matching_option"})
    return item.model_copy(update={"status": "filled", "value": found[0]})
