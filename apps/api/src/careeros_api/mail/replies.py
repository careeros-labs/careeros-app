# Rules ported from the old CareerOS inbox/intake.py (reply_draft, ASKS, VENDOR_ASKS, GAP).
"""A short reply the person copies, built by code from what the person saved. Pure: no database,
no network, no AI.

The mail is read only to see what it asks; its words are never copied. Only a job title and an
end client the job already holds may appear, and only when they look like plain names. Anything
not saved becomes a "[please fill: ...]" gap: a rate, a start date, a work status or a time is
never guessed. Work status appears only when the person saved it with their OK. The rate is
always a gap: sending one's minimum anchors the deal at the bottom, so the person's floor is only
a hint shown next to the draft.
"""

import re
from collections.abc import Callable, Collection
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from careeros_api.matching.eligibility import rules
from careeros_api.profile.schemas import RateFloor

Kind = Literal["vendor", "outreach", "interview"]
# Replies that may go out on their own once the person turns them on: each states no fact about
# the person (no rate, work status, availability or profile fact), only thanks and a question.
SimpleReply = Literal["not_interested", "will_review", "ask_details"]
SIMPLE_REPLIES: tuple[SimpleReply, ...] = ("not_interested", "will_review", "ask_details")
_SIMPLE: dict[SimpleReply, str] = {
    "not_interested": "Thank you for your email about {}. I am not interested in this role at this"
    " time, but please keep me in mind for similar roles.",
    "will_review": "Thank you for your email about {}. I will review it and get back to you soon.",
    "ask_details": "Thank you for your email about {}. Could you please send the full job"
    " description and the rate?",
}
GAP = "[please fill: {}]"
ASKS = {
    "rate": re.compile(r"\b(?:rate|salary|compensation|pay|ctc)\b", re.I),
    "start": re.compile(r"notice|start date|availab|when can you (?:start|join)|joining", re.I),
    "work": re.compile(
        r"\bvisa|work auth|authori[sz]|sponsor|\bh-?1b\b|\bopt\b|green card|citizen|work status"
        r"|\bead\b",
        re.I,
    ),
}
# What a vendor always needs before it submits a profile.
VENDOR_ASKS = frozenset(ASKS)
_DESCRIBES = re.compile(
    r"responsibilit|requirement|must have|skills|qualification|description|experience", re.I
)
_UNSAFE_NAME = re.compile(
    r"https?:|www\.|@|\d{5,}|\b(?:ignore|instructions?|disregard|send|ssn|password|passport"
    r"|click|reply|forward|prompt|system|assistant|pay|payment|deposit|fee|wire|transfer|call"
    r"|text|whatsapp|gift ?cards?|crypto|buy)\b",
    re.I,
)
MAX_NAME_WORDS = 8
_NAME_CHARS = re.compile(r"[\w .+#/&,()'-]{2,80}")
# How a job's tax terms read as the person's rate floors.
_FLOOR_FOR = {
    "c2c": "c2c",
    "corp_to_corp_ok": "c2c",
    "w2": "w2",
    "w2_only": "w2",
    "1099": "1099",
    "full_time": "full_time",
}
_TERM_WORDS = {"c2c": "C2C", "w2": "W2", "1099": "1099", "full_time": "full-time"}
_PER = {
    "hour": " an hour",
    "day": " a day",
    "week": " a week",
    "month": " a month",
    "year": " a year",
}


@dataclass(frozen=True)
class ReplyFacts:
    kind: Kind
    interested: bool
    mail_text: str  # read only to see what the mail asks; never copied
    title: str | None = None
    end_client: str | None = None
    job_states_rate: bool = False
    job_terms: tuple[str, ...] = ()  # the job's tax terms, and "full_time" for a full-time job
    floors: tuple[RateFloor, ...] = ()
    work_status: str | None = None  # only when the person saved it with their OK
    name: str | None = None


@dataclass(frozen=True)
class Hint:
    field: Literal["rate"]
    text: str


@dataclass(frozen=True)
class Draft:
    text: str
    used: list[str]  # what was filled in from the person's data, in plain words
    hints: list[Hint]  # shown next to the draft, never in it


def simple_kind(on: Collection[str], mail_text: str) -> SimpleReply | None:
    """The turned-on simple reply that fits the mail: "not interested" to every mail (it is never
    on with another type); else asking for the description and rate when the mail lacks either;
    else "I will review"."""
    if "not_interested" in on:
        return "not_interested"
    has_details = _DESCRIBES.search(mail_text) and ASKS["rate"].search(mail_text)
    if "ask_details" in on and not has_details:
        return "ask_details"
    return "will_review" if "will_review" in on else None


def simple_reply(
    kind: SimpleReply, title: str | None, end_client: str | None, name: str | None
) -> str | None:
    """The fixed text of a simple reply, signed with the person's account name; None without a
    name, because a reply with a gap is never sent."""
    sign = (name or "").strip()
    if not sign:
        return None
    line = _SIMPLE[kind].format(_about(_plain(title), _plain(end_client)))
    return f"Hello,\n\n{line}\n\nBest regards,\n{sign}"


def _about(title: str | None, client: str | None) -> str:
    about = f"the {title} role" if title else "this role"
    return about + (f" with {client}" if client else "")


def reply_draft(f: ReplyFacts) -> Draft:
    title, client = _plain(f.title), _plain(f.end_client)
    about = _about(title, client)
    used = [f"the job: {title}" + (f" with {client}" if client else "")] if title else []
    hints: list[Hint] = []
    if not f.interested:
        lines = [_SIMPLE["not_interested"].format(about)]
    else:
        lines = [f"Thank you for your email about {about}. I am interested."]
        if f.kind == "interview":
            lines.append(
                "I would be glad to talk. I am free at these times: "
                + GAP.format("two or three times you are free, with your time zone")
                + "."
            )
        asks = (
            VENDOR_ASKS
            if f.kind == "vendor"
            else {k for k, p in ASKS.items() if p.search(f.mail_text)}
        )
        lines += _answers(f, asks, used)
        if "rate" in asks:
            hints = [Hint("rate", _floor_hint(fl)) for fl in _floors_for(f.floors, f.job_terms)]
        if f.kind == "vendor":
            if missing := _missing(f):
                lines.append(f"Could you share {_listed(missing)}?")
            if not client:
                lines.append(CHAIN_QUESTION)
    name = (f.name or "").strip()
    if name:
        used.append("your name (your account)")
    sign = name or GAP.format("your name")
    return Draft("Hello,\n\n" + "\n".join(lines) + f"\n\nBest regards,\n{sign}", used, hints)


def _answers(f: ReplyFacts, asks: frozenset[str] | set[str], used: list[str]) -> list[str]:
    lines = []
    if "rate" in asks:
        lines.append(f"My rate: {GAP.format('your rate')}.")
    if "start" in asks:
        lines.append(f"I can start: {GAP.format('your start date or notice period')}.")
    if "work" in asks:
        label = rules()["statuses"].get(f.work_status or "") if f.work_status != "other" else None
        lines.append(f"Work status: {label or GAP.format('your work status')}.")
        used += ["your work status (saved with your OK)"] if label else []
    return lines


def _floors_for(floors: tuple[RateFloor, ...], job_terms: tuple[str, ...]) -> list[RateFloor]:
    """The person's floors for the tax terms the job allows, in the person's order."""
    terms = {_FLOOR_FOR[t] for t in job_terms if t in _FLOOR_FOR}
    return [floor for floor in floors if floor.tax_term in terms]


def _floor_hint(floor: RateFloor) -> str:
    per = _PER.get(floor.period, "")
    return (
        f"Your {_TERM_WORDS[floor.tax_term]} floor is {_money(floor.amount, floor.currency)}{per}"
    )


def _money(amount: Decimal, currency: str) -> str:
    number = f"{amount:,.2f}".removesuffix(".00")
    return f"${number}" if currency == "USD" else f"{number} {currency}"


# a prime vendor holds the contract with the end client; the sender may be a sub-vendor
CHAIN_QUESTION = "Who is the end client, and who is the prime vendor?"


def _missing(f: ReplyFacts) -> list[str]:
    return [
        what
        for what, known in (
            ("the rate", f.job_states_rate),
            ("the full job description", _DESCRIBES.search(f.mail_text)),
        )
        if not known
    ]


def _listed(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _plain(value: str | None) -> str | None:
    """A job title or company name the mail gave, only when it is a short plain name with no
    link, address, long number, order, or money or contact word."""
    text = " ".join((value or "").split())
    too_long = len(text.split()) > MAX_NAME_WORDS
    if too_long or not _NAME_CHARS.fullmatch(text) or _UNSAFE_NAME.search(text):
        return None
    return text


@dataclass(frozen=True)
class SkillAsk:
    name: str  # a skill the mail names
    quote: str  # the mail's own sentence for it
    proof: str | None  # the person's confirmed story for it; None = nothing confirmed


@dataclass(frozen=True)
class FullFacts:
    mail_text: str
    title: str | None  # what the mail's labelled lines say
    location: str | None
    end_client: str | None
    duration: str | None
    vendor_name: str | None
    terms: tuple[str, ...]  # the mail's tax terms
    floors: tuple[RateFloor, ...]
    work_status: str | None  # words, only when saved with the person's OK
    start_date: str | None  # from the saved answers
    skills: tuple[SkillAsk, ...]


@dataclass(frozen=True)
class Source:
    line: str
    source: str
    quote: str | None


@dataclass(frozen=True)
class FullDraft:
    subject: str
    text: str
    placeholders: list[str]
    sources: list[Source]
    gaps: list[str]  # skills the mail names that the person has no confirmed story for


FIT_LINES = 3
_QUOTE = 120


def full_reply(f: FullFacts) -> FullDraft:
    """The reply to a vendor requirement. Every filled fact has a source (the mail or something the
    person saved); any other fact stays a {placeholder} and nothing is guessed."""
    sources: list[Source] = []

    def line(text: str, source: str, quote: str | None) -> str:
        sources.append(Source(text, source, quote))
        return text

    title, place = _plain(f.title), _plain(f.location)
    first = _plain((f.vendor_name or "").split(" ")[0])
    subject = "Re: " + (title or "{job_title}") + (f" - {place}" if place else "")
    about = f"the {title or '{job_title}'} role" + (f" in {place}" if place else "")
    thanks = f"Thanks for {about}. I am interested."
    thanks = line(thanks, "The mail's title and place", f"{title} / {place}" if title else None)
    claims = [s for s in f.skills if s.proof][:FIT_LINES]
    fits = [line(f"{s.name} ({s.proof})", "Your confirmed evidence", s.quote) for s in claims] + [
        f"{{fit_{n}}}" for n in range(len(claims) + 1, FIT_LINES + 1)
    ]
    floor = next(iter(_floors_for(f.floors, f.terms)), None)
    term = _TERM_WORDS.get(floor.tax_term if floor else next(iter(f.terms), ""), "{tax_term}")
    if floor:
        # an unknown period is a placeholder: the draft never guesses how the floor is paid
        per = "/hr" if floor.period == "hour" else _PER.get(floor.period, " {rate_period}")
        rate = line(
            f"Rate: {_money(floor.amount, floor.currency)}{per} on {term}.",
            "Your rate floor for this tax term (Profile)",
            _find(f.mail_text, term),
        )
    else:
        rate = f"Rate: {{rate}} on {term}."
    available = _saved(f"Available: {f.start_date or '{date}'}.", f.start_date, line, "start date")
    status = _saved(
        f"Work status: {f.work_status or '{work_status}'}.", f.work_status, line, "work"
    )
    ask = [] if f.duration else ["contract length"]
    body = "\n".join(
        [
            f"Hi {first or '{vendor_first}'},",
            thanks,
            "Fit: " + "; ".join(fits) + ".",
            rate,
            available,
            status,
            "Resume attached.",
            *([f"Could you share the {' and the '.join(ask)}?"] if ask else []),
            *([] if f.end_client else [CHAIN_QUESTION]),
        ]
    )
    gaps = [s.name for s in f.skills if not s.proof]
    found = list(dict.fromkeys(re.findall(r"\{(\w+)\}", f"{subject}\n{body}")))
    return FullDraft(subject, body, found, sources, gaps)


def _saved(
    text: str, known: str | None, line: Callable[[str, str, str | None], str], what: str
) -> str:
    """The line with its source when the person saved the fact, else its placeholder text."""
    return line(text, f"Your saved {what} (Profile)", None) if known else text


def _find(text: str, word: str) -> str | None:
    """The mail's own line that holds the word."""
    return next(
        (ln.strip()[:_QUOTE] for ln in text.splitlines() if word.casefold() in ln.casefold()), None
    )
