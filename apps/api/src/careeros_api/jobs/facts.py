"""Turn what a source said into facts with proof. No proof means "unknown", never a guess."""

import hashlib
import json
import re
from bisect import bisect_left, bisect_right
from decimal import Decimal, InvalidOperation
from typing import Any

from careeros_api.jobs.audience import audience
from careeros_api.jobs.employment import employment_type
from careeros_api.jobs.levels import level
from careeros_api.jobs.pay_text import pay_in_text
from careeros_api.jobs.poster import poster_kind
from careeros_api.jobs.posting_notices import posting_notices
from careeros_api.jobs.quality import quality_flags
from careeros_api.jobs.requirements import education, years_experience
from careeros_api.jobs.schemas import Pay, RawJob
from careeros_api.jobs.text import SENTENCES, clip, sentence_with
from careeros_api.jobs.work_authorization import work_authorization

SCHEMA_VERSION = 1
# A new value re-reads stored jobs with the new rules.
RULES_VERSION = "requirements-fees-1-traps-5-notices-1"
UNKNOWN: dict[str, Any] = {"value": "unknown"}

_WORKPLACE = {"remote": "remote", "hybrid": "hybrid", "onsite": "onsite", "on-site": "onsite"}
# Whole words only: "International" must never read as "intern". First match wins.
_EMPLOYMENT = tuple(
    (re.compile(pattern, re.IGNORECASE), value)
    for pattern, value in (
        (r"\bcontract[- ]to[- ]hire\b", "contract_to_hire"),
        (r"\bcontract(or)?\b", "contract"),
        (r"\bintern(ship)?\b", "internship"),
        (r"\btemporary\b|\btemp\b", "temporary"),
        (r"\bpart[- ]?time\b", "part_time"),
        (r"\bfull[- ]?time\b", "full_time"),
    )
)
# C2C, W2 and 1099 as whole words ("W2Q" and "Suite 10990" are not terms).
_TAX = re.compile(
    r"(?<!\w)(?:(?P<c2c>c2c|corp[- ]?(?:to|2)[- ]?corp)|(?P<w2>w-?2)|(?P<t1099>1099))(?![\w-])",
    re.IGNORECASE,
)
_WORDS = re.compile(r"[\w']+")
# Inside one clause: a refusing word up to 5 words before a term ("not able to work with C2C"), a
# "not" up to 5 words after it ("C2C is not an option"), or a bare "no" right after it ("C2C: No").
_NEAR = 5
_REFUSING = {
    "no",
    "none",
    "not",
    "non",
    "nor",
    "cannot",
    "unable",
    "never",
    "without",
    "except",
    "excluding",
}
_REFUSE_AFTER = {"not", "cannot", "never"}
_LIST_WORDS = {"or", "and", "nor", "no", "c2c", "corp", "to", "2", "w", "w2", "1099"}
# Commas and colons do not end a clause: "Sorry, C2C, 1099 not accepted" is one refusal.
# Looked for right after one word, never by copying the rest of the clause (that was quadratic).
_ONLY_NEXT = re.compile(r"\s*only", re.IGNORECASE)
_PHRASE_END = re.compile(r"\s*(?:[.,;!)]|\Z)")
_CLAUSES = re.compile(r"[;()\[\]]")
# Title parts split at dashes, bars, commas and brackets; "/" stays inside "C2C/W2".
_TITLE_PARTS = re.compile(r"[\u2013\u2014|,()\[\]]|\s-\s")
_TERM_ONLY_WORDS = {"c2c", "corp", "to", "w", "2", "w2", "1099", "only", "or", "and", "ok", "no"}
_REMOTE = re.compile(r"\bremote\b", re.IGNORECASE)
# "No remote", "Remote not available", "Non-remote": any of these words anywhere means no proof.
_NEGATED = re.compile(r"\b(no|not|non)\b", re.IGNORECASE)
# W2 refused in so many words ("No W2", "no W2 available"), not "not considered for this W2 role".
_NO_W2 = re.compile(r"\b(?:no|not|without)\s+w-?2\b", re.IGNORECASE)
# Said only in the text, when the board gives no field: a clear phrase about where you work ("hybrid
# role", "3 days a week in the office"), one kind only, in a sentence with no "not", and no word of
# remote anywhere. "Our hybrid team" or "hybrid thinking" says nothing about it.
_HYBRID = re.compile(
    r"\bhybrid\s+(?:role|position|job|schedule|arrangement|work\s+(?:schedule|arrangement))\b"
    r"|\b(?:two|three|four|2|3|4)\s+days\s+(?:a|per|each)\s+week\s+(?:in|at)\s+(?:the|our)\b"
    r"|\b(?:in|at)\s+(?:the|our)\s+(?:\w+\s+)?office\s+(?:two|three|four|2|3|4)\s+days\s+"
    r"(?:a|per|each)\s+week\b"
    r"|\bhybrid\s*[-\u2013\u2014:]\s*(?:two|three|four|[2-4])(?:\s*[-\u2013]\s*[2-5])?\s+days\b"
    r"|\b(?:two|three|four|2|3|4)\s+days\s+(?:a|per|each)\s+week\s+in\s+(?:the\s+)?office\b",
    re.IGNORECASE,
)
_IN_OFFICE = re.compile(
    r"\b(?:in[- ]office|on[- ]?site)\s+(?:role|position|job)\b"
    r"|\b(?:on[- ]?site|in[- ]office|in\s+the\s+office)\s+(?:five|5)\s+days"
    r"(?:\s+(?:a|per|each)\s+|\s*/\s*)week\b",
    re.IGNORECASE,
)


def to_facts(job: RawJob, company: str | None = None) -> dict[str, Any]:
    """company: the employer's name: the job's own (a feed of many companies) or else the company
    whose own job board listed it."""
    tax_terms = tax_terms_in(job.title, job.text)
    given = _employment(job.employment)
    return {
        "location": _given(list(job.locations)) if job.locations else UNKNOWN,
        "workplace": _workplace(job),
        # The board's own field wins; without one, the title and text may say it.
        "employment_type": given
        if given is not UNKNOWN
        else employment_type(job.title, job.text, tax_terms["value"]),
        "tax_terms": tax_terms,
        "level": level(job.title),
        "pay": _pay(job.pay) if job.pay else _pay_from_text(job.text),
        "poster_kind": poster_kind(
            company, job.text, own_board=company is not None and job.company is None
        ),
        **work_authorization(job.text),
        **audience(job.title, job.text),
        **posting_notices(job.text, job.locations),
        "years_experience": years_experience(job.text),
        "education": education(job.text),
        # The title too: "Software Engineer - Talent Pool" says it in the title only.
        "quality_flags": quality_flags(f"{job.title}\n{job.text}", job.apply_url or job.url),
    }


def content_hash(job: RawJob, company: str | None = None) -> bytes:
    """Changes whenever anything we show about the job changes."""
    parts = [
        job.title,
        job.url,
        job.apply_url or "",
        job.text,
        json.dumps(to_facts(job, company), sort_keys=True),
    ]
    if job.company:  # only then, so every job read before keeps its hash
        parts.append(job.company)
    return hashlib.sha256("\x1f".join(parts).encode()).digest()


def board_fields(facts: dict[str, Any]) -> dict[str, Any]:
    """The board's own fields (RawJob keyword arguments) read back from facts written earlier: a job
    row keeps only its title, links and text. A board employment text that no rule knew was never
    kept, so it stays lost."""
    given = {
        name: fact
        for name, fact in facts.items()
        if isinstance(fact, dict) and fact.get("source") == "source_field"
    }
    fields: dict[str, Any] = {}
    places = given.get("location", {}).get("value")
    if isinstance(places, list):
        fields["locations"] = tuple(str(place) for place in places)
    if "workplace" in given:
        fields["workplace"] = given["workplace"].get("value")
        fields["workplace_quote"] = given["workplace"].get("quote")
    if "employment_type" in given:
        fields["employment"] = given["employment_type"].get("quote")
    pay = given.get("pay", {}).get("value")
    if isinstance(pay, dict):
        currency = pay.get("currency")
        fields["pay"] = Pay(
            _decimal(pay.get("min")),
            _decimal(pay.get("max")),
            None if currency == "unknown" else currency,
            pay.get("period") or "unknown",
            pay.get("raw_text") or "",
        )
    return fields


def _decimal(value: Any) -> Decimal | None:
    try:
        return None if value is None else Decimal(str(value))
    except InvalidOperation:
        return None


def _given(value: Any, quote: str | None = None) -> dict[str, Any]:
    return {"value": value, "quote": quote, "source": "source_field", "confidence": 1.0}


def _workplace(job: RawJob) -> dict[str, Any]:
    given = _WORKPLACE.get((job.workplace or "").strip().lower())
    if given:
        return _given(given, job.workplace_quote)
    remote_place = next(
        (loc for loc in job.locations if _REMOTE.search(loc) and not _NEGATED.search(loc)), None
    )
    if remote_place:
        return {"value": "remote", "quote": remote_place, "source": "rules", "confidence": 0.9}
    if _REMOTE.search(job.text):
        return UNKNOWN
    hybrid, onsite = sentence_with(_HYBRID, job.text), sentence_with(_IN_OFFICE, job.text)
    if bool(hybrid) == bool(onsite) or _NEGATED.search(hybrid or onsite or ""):
        return UNKNOWN
    said = hybrid or onsite
    return {
        "value": "hybrid" if hybrid else "onsite",
        "quote": said,
        "source": "rules",
        "confidence": 0.8,
    }


def _employment(text: str | None) -> dict[str, Any]:
    for pattern, value in _EMPLOYMENT:
        if text and pattern.search(text):
            return _given(value, text)
    return UNKNOWN


def tax_terms_in(title: str, text: str) -> dict[str, Any]:
    """The tax-terms fact of a posting: its text and the title parts that only name terms."""
    return _tax_terms("\n".join([*_title_terms(title), text]))


def _tax_terms(text: str) -> dict[str, Any]:
    """Only terms a sentence plainly allows or refuses. A clause with a refusal that does not
    clearly point at the term says nothing about it, and a term both allowed and refused is
    unclear: no proof means unknown, never a guess."""
    allowed: set[str] = set()
    refused: set[str] = set()
    quote = None
    for sentence in SENTENCES.split(text):
        found = False
        for clause in _CLAUSES.split(sentence):
            mentions = list(_TAX.finditer(clause))
            if not mentions:
                continue
            # The clause's words are found once, so many mentions cost n log n, not n squared.
            words = _Words(clause)
            for m in mentions:
                said = _read_term(clause, m, words, alone=len(mentions) == 1)
                if said is not None:
                    (refused if said[0] == "refused" else allowed).add(said[1])
                    found = True
        if found and quote is None:
            quote = clip(sentence.strip(), _TAX.search(sentence))
    terms = {t for t in allowed if t.removesuffix("_only") not in refused}
    if "w2_only" in terms:
        terms.discard("w2")
    terms |= _refusals(allowed, refused, text)
    if not terms:
        return UNKNOWN
    return {"value": sorted(terms), "quote": quote, "source": "rules", "confidence": 0.9}


def _refusals(allowed: set[str], refused: set[str], text: str) -> set[str]:
    """no_c2c and no_w2, each only when that term is refused and never allowed."""
    found = set()
    if "c2c" in refused and "c2c" not in allowed:
        found.add("no_c2c")
    if "w2" in refused and not {"w2", "w2_only"} & allowed and _NO_W2.search(text):
        found.add("no_w2")
    return found


def _title_terms(title: str) -> list[str]:
    """Title parts that hold nothing but tax terms ("(C2C/W2)", "Only W2"). In "W2 Payroll
    Specialist" or "C2C Sales Recruiter" the term names the work, not how it is paid."""
    return [
        part.strip()
        for part in _TITLE_PARTS.split(title)
        if _TAX.search(part) and {w.lower() for w in _WORDS.findall(part)} <= _TERM_ONLY_WORDS
    ]


class _Words:
    """The words of one clause, with what _read_term asks about them."""

    def __init__(self, clause: str) -> None:
        self.found = list(_WORDS.finditer(clause))
        self.starts = [w.start() for w in self.found]
        self.ends = [w.end() for w in self.found]
        self.any_refusing = any(_is(clause, w, _REFUSING) for w in self.found)

    def before(self, clause: str, at: int, count: int) -> list[re.Match[str]]:
        """The last `count` words that end by `at`; a word cut at `at` counts as its first part."""
        j = bisect_right(self.ends, at)
        near = self.found[max(0, j - count) : j]
        if j < len(self.found) and self.starts[j] < at:
            cut = _WORDS.match(clause, self.starts[j], at)
            near = [*near, cut][-count:] if cut else near
        return near

    def after(self, clause: str, at: int, count: int) -> list[re.Match[str]]:
        """The first `count` words from `at` on; a word cut at `at` counts as its last part."""
        k = bisect_left(self.starts, at)
        near = self.found[k : k + count]
        cut = _WORDS.match(clause, at)
        if cut and (k == len(self.found) or self.starts[k] != at):
            near = [cut, *near][:count]
        return near


def _read_term(
    clause: str, m: re.Match[str], words: _Words, *, alone: bool
) -> tuple[str, str] | None:
    """("allowed" or "refused", term) for one mention, or None when the clause is unclear:
    in a clause with any refusing word, only the terms it plainly points at count."""
    term = "c2c" if m["c2c"] else "w2" if m["w2"] else "1099"
    before = words.before(clause, m.start(), _NEAR)
    after = words.after(clause, m.end(), _NEAR)
    next_to = [w[0].lower() for w in before[-1:] + after[:1]]
    # "Form W-2" is a tax form; "No C2C restrictions" is a double negative we do not guess at.
    if "form" in next_to or {"restriction", "restrictions"} & set(next_to):
        return None
    near = [w for w in before if _is(clause, w, _REFUSING)]
    near += [w for w in after if _is(clause, w, _REFUSE_AFTER)]
    # A bare "no" right after a term refuses it only when it ends the phrase ("C2C: No"), not in
    # "C2C, no third-party vendors".
    near += [w for w in after[:1] if w[0].lower() in ("no", "none") and _ends_phrase(clause, w)]
    if any(_points_at(clause, w, m) for w in near):
        return ("refused", term)
    # "1099 only, no W2": a term with "only" right after it is plainly allowed, whatever else the
    # clause refuses.
    if after[:1] and after[0][0].lower() == "only":
        return ("allowed", "w2_only" if term == "w2" and alone else term)
    if words.any_refusing:
        return None
    # "C2C or W2 only" lists two terms; only a lone W2 with "only" next to it is W2 only.
    return ("allowed", "w2_only" if term == "w2" and alone and "only" in next_to else term)


def _is(clause: str, word: re.Match[str], refusals: set[str]) -> bool:
    text = word[0].lower()
    if text == "not" and _ONLY_NEXT.match(clause, word.end()):
        return False  # "Not only W2 but also C2C" refuses nothing
    return text in refusals or text.endswith("n't")


def _ends_phrase(clause: str, word: re.Match[str]) -> bool:
    return _PHRASE_END.match(clause, word.end()) is not None


def _points_at(clause: str, word: re.Match[str], term: re.Match[str]) -> bool:
    """A refusal reaches past a comma only across other terms: "No C2C, 1099 or W2" refuses all
    three, but in "We do not sponsor, W2 or C2C" the "not" is about sponsoring."""
    gap = (
        clause[word.end() : term.start()]
        if word.start() < term.start()
        else clause[term.end() : word.start()]
    )
    return "," not in gap or all(w.lower() in _LIST_WORDS for w in _WORDS.findall(gap))


def _pay_from_text(text: str) -> dict[str, Any]:
    pay = pay_in_text(text)
    if pay is None:
        return UNKNOWN
    fact = _pay(pay)
    return fact | {"source": "rules", "confidence": 0.9}


def _pay(pay: Pay | None) -> dict[str, Any]:
    if pay is None or (pay.min is None and pay.max is None):
        return UNKNOWN
    value = {
        "min": None if pay.min is None else str(pay.min),
        "max": None if pay.max is None else str(pay.max),
        "currency": pay.currency or "unknown",
        "period": pay.period,
        "raw_text": pay.raw_text,
    }
    return _given(value, pay.raw_text or None)
