"""The deal facts of a vendor mail, read from its own labelled lines ("Location: Charlotte, NC",
"Start Date: ASAP") and its first polite request ("Please share your resume…"). Each fact keeps the
line it came from, word for word: no quote, no fact (careeros-architecture product/requirements.md
CO-MAIL-12). Read by a rule from someone else's words, so "fairly_sure", never "sure" (CO-UX-15;
frontend/design.md rule 10). The mail is untrusted text: it is only shown, never followed.
"""

import re

from careeros_api.mail.schemas import DealFactName, DealFactOut

MAX_VALUE, MAX_QUOTE = 120, 200
_LABELS: dict[DealFactName, tuple[str, ...]] = {
    "end_client": ("end client", "end-client", "client name", "client"),
    "location": ("job location", "work location", "locations", "location"),
    "rate": ("pay rate", "hourly rate", "compensation", "budget", "salary", "rate", "pay"),
    "length": ("contract duration", "project duration", "contract length", "duration", "length"),
    "start": ("start date", "project start", "joining date", "start"),
}
_LABEL = {label: name for name, labels in _LABELS.items() for label in labels}
_ANY = "|".join(re.escape(label) for label in sorted(_LABEL, key=len, reverse=True))
_DASHES = "\u2013\u2014"  # en and em dash
_BULLETS = "\u2022\u00b7"
_CELL = re.compile(rf"(?P<label>{_ANY})[ \t]*[:=\-{_DASHES}][ \t]*(?P<value>\S.*)", re.I)
_LEADING = re.compile(rf"^[\s>{_BULLETS}*-]+")
_TAX = {"c2c": "C2C", "corp to corp": "C2C", "corp-to-corp": "C2C", "w2": "W2", "w-2": "W2"}
_TAX_WORD = re.compile(r"\b(c2c|corp[ -]to[ -]corp|w-?2|1099)\b", re.I)
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
_ASK = re.compile(
    r"^(?:please|kindly|can you|could you|would you)\b.{0,200}?"
    r"\b(?:share|send|reply|confirm|let (?:me|us) know|update|call)\b",
    re.I,
)


def _cells(text: str) -> list[str]:
    return [
        _LEADING.sub("", cell).strip() for line in text.splitlines() for cell in line.split("|")
    ]


def _fact(name: DealFactName, value: str, quote: str) -> DealFactOut:
    value = value.strip().rstrip(" ,;")[:MAX_VALUE]
    return DealFactOut(name=name, value=value, quote=quote[:MAX_QUOTE], certainty="fairly_sure")


def deal_facts(text: str) -> list[DealFactOut]:
    """The first of each fact the mail states, in the order the facts are named above."""
    found: dict[DealFactName, DealFactOut] = {}
    for cell in _cells(text):
        match = _CELL.fullmatch(cell)
        if not match:
            continue
        name = _LABEL[match["label"].casefold()]
        found.setdefault(name, _fact(name, match["value"], cell))
        if name == "rate" and "tax_terms" not in found:
            terms = dict.fromkeys(
                _TAX.get(w.casefold(), w.upper()) for w in _TAX_WORD.findall(match["value"])
            )
            if terms:
                found["tax_terms"] = _fact("tax_terms", ", ".join(terms), cell)
    for line in text.splitlines():
        for sentence in _SENTENCE.split(line.strip()):
            if "ask" not in found and _ASK.match(sentence):
                found["ask"] = _fact("ask", sentence, sentence)
    order: tuple[DealFactName, ...] = (
        *("rate", "tax_terms", "end_client", "location", "length", "start", "ask"),
    )
    return [found[name] for name in order if name in found]
