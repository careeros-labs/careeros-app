"""CO-ANS-06: "Have you worked for this company before?" from what the person confirmed on their
resume, never guessed. Only "Yes" is ever filled, and only for the company whose form it is: the
job's own poster, and the company the question names when it names one. Everything else is a
check the person decides: work at the end client (the form may be a vendor's), work there through
a vendor (forms differ on whether it counts), or a record that differs from the person's own saved
answer (which is kept). Having no record proves nothing. Names match loosely (norm_company), so
every proof shows both names exactly as written.
"""

import re

from careeros_api.jobs.requisitions import norm_company
from careeros_api.profile import answers
from careeros_api.profile.schemas import EngagementIn, FormQuestion, MatchItem

_DIRECT_TAX = {"w2", None}
# "Have you worked for TechVendor Inc?": ANY words after "worked for/at/by/with" or "employed
# at/by" name a company ("google", "iRobot" too), unless they only mean this company.
_NAMED = re.compile(
    r"\b(?:worked|employed)\s+(?:for|at|by|with)\s+(.{1,80}?)"
    r"\s*(?:\?|$|\(|\b(?:before|in|or|previously|ever|within|since|during|last|past|currently)\b)",
    re.IGNORECASE,
)
_THIS = {
    "us",
    "here",
    "this company",
    "our company",
    "the company",
    "this employer",
    "this organization",
    "this organisation",
    "our organization",
    "the organization",
}
# "in the last 12 months", "since 2023", "currently": the entry's dates are not checked here.
_WINDOW = re.compile(
    r"\b(?:last|past|within|since|during|currently|current|recent(?:ly)?|now|(?:19|20)\d\d)\b",
    re.IGNORECASE,
)


def worked_before(
    item: MatchItem,
    question: FormQuestion,
    poster: str | None,
    client: str | None,
    entries: list[tuple[int, EngagementIn]],
) -> MatchItem:
    """`poster`: the job's own company; `client`: the end client its posting names (as written);
    `entries`: (line, confirmed entry)."""
    named = _named(question.text)
    if named and not (poster and norm_company(named) == norm_company(poster)):
        poster = None  # it names a company that is not this one (or not surely): never filled
    for line, e in entries:
        eor = e.employer_of_record
        if not (eor and e.tax_type in _DIRECT_TAX and not e.vendor):
            continue
        said = f'your confirmed entry, line {line}: "{eor}"' + (
            " (W2)" if e.tax_type == "w2" else ""
        )
        if poster and norm_company(eor) == norm_company(poster):
            return _this_company(item, question, said, poster)
        if client and norm_company(eor) == norm_company(client):
            form = f' ("{named or poster}")' if (named or poster) else ""
            return _check(
                item,
                f'you worked at "{eor}" directly ({said}), the end client of this job; this form'
                f" may be the vendor's{form}.",
            )
    for line, e in entries:
        if (e.client and client and norm_company(e.client) == norm_company(client)) or (
            e.client and poster and norm_company(e.client) == norm_company(poster)
        ):
            through = e.vendor or e.implementation_partner or e.employer_of_record or "a vendor"
            return _check(
                item,
                f'you worked at "{e.client}" through "{through}"'
                f" (your confirmed entry, line {line}). Some forms count this, some do not.",
            )
    return item


def _this_company(item: MatchItem, question: FormQuestion, said: str, poster: str) -> MatchItem:
    """A direct job at this very company: Yes, unless the person saved their own answer or the
    question asks about a time the entry's dates are not checked against."""
    if item.status == "filled":  # the person's own saved answer is kept
        return _check(item, f'{said} matches this job ("{poster}").')
    if _WINDOW.search(question.text):  # a job there long ago is no "in the last year"
        return _check(item, f"{said} matches this job; the question asks about a time.")
    proof = f'{said[0].upper()}{said[1:]}; this job: "{poster}".'
    value = answers.pick(True, question.options) if question.options else "Yes"
    if value is None:
        return item.model_copy(update={"reason": "no_matching_option", "proof": proof})
    return item.model_copy(
        update={"status": "filled", "value": value, "reason": None, "proof": proof}
    )


def _check(item: MatchItem, why: str) -> MatchItem:
    return item.model_copy(update={"proof": f"Check: {why} You choose."})


def _named(text: str) -> str | None:
    found = _NAMED.search(text)
    if not found:
        return None
    name = re.sub(r"^the\s+", "", found[1].strip(" ,.'"), flags=re.IGNORECASE)
    return None if name.casefold() in _THIS or f"the {name}".casefold() in _THIS else name
