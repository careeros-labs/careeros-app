"""Requests for ID, tax or bank papers in a mail, each with the mail's own words.

Such a mail never gets a reply draft: these papers go out only after a written offer, and the
person sends them, never CareerOS. A mention is not a request: "we never ask for your SSN",
"must have a valid passport" and "GC-EAD candidates welcome" are not flagged."""

import re
from dataclasses import dataclass

from careeros_api.jobs.quality import _FOLD
from careeros_api.mailrules.message import Message, all_text, quote

ITEM_NAMES = {
    "ssn": "Social Security number",
    "date_of_birth": "date of birth",
    "i94": "I-94 record",
    "i797": "I-797 notice",
    "bank": "bank details",
    "a_number": "A-number",
    "passport": "passport",
    "visa": "visa or work permit copy",
    "green_card": "green card copy",
    "ead": "EAD card",
    "id_card": "driver's licence or ID",
}
# These are nothing but personal identifiers: any mention counts unless it is negated.
_ALWAYS = {
    "ssn": r"\blast (?:4|four)(?: digits)?(?: of)?(?: (?:your|the))? (?:ssn|social)\b"
    r"|\b(?:s\.?\s?s\.?\s?n|itin)\b|\bsocial security(?: number| no\.?| card)?\b(?! admin)",
    "date_of_birth": r"\b(?:date of birth|birth ?date|d\.?o\.?b)\b",
    "i94": r"\bi-?94\b",
    "i797": r"\bi-?797[a-c]?\b",
    "bank": r"\bbank (?:account|details|info\w*|statements?)\b|\brouting (?:number|no\b|#)"
    r"|\bvoid(?:ed)? (?:check|cheque)\b|\bdirect deposit (?:form|details|info\w*)\b",
    "a_number": r"\b(?:a-?number|alien (?:registration )?number|uscis (?:number|#))",
}
# These words also name a status or a requirement, so they count only with an ask ("send",
# "share") before them or a copy word ("copy", "scan", "number") next to them.
_WITH_ASK = {
    "passport": r"\bpassports?\b",
    "visa": r"\b(?:visas?(?!\s*(?:status|sponsor\w*|types?|transfer|:))|work permit|i-?20)\b",
    "green_card": r"\b(?:green card|gc)\b(?!\s*(?:holders?|status|-?ead))",
    "ead": r"\bead\b(?!\s*(?:holders?|status))",
    "id_card": r"\b(?:driver[\u2019']?s?|driving) licen[cs]es?\b"
    r"|\bdl\b(?=\s*(?:cop|scan|photo|number|#))"
    r"|\b(?:state|photo|government)[- ]?(?:issued )?(?:photo )?id\b|\bid (?:card|proof)\b"
    r"|\b(?:copy|photo|scan|picture) of (?:your |a )?(?:photo )?id\b",
}
_ITEMS = re.compile(
    "|".join(f"(?P<{name}>{pattern})" for name, pattern in (_ALWAYS | _WITH_ASK).items()), re.I
)
_ASK = re.compile(
    r"\b(?:send|share|provide|upload|attach|e-?mail|submit|forward|text (?:me|us)|reply with"
    r"|furnish|give us)\b",
    re.I,
)
_COPY = re.compile(
    r"\b(?:cop(?:y|ies)|scan(?:ned|s)?|photos?|pictures?|images?|front and back|pdf|numbers?"
    r"|documents?)\b|#",
    re.I,
)
_NEGATED_BEFORE = re.compile(
    r"(?:\bnever|\bnot|n[\u2019']t|\bno need to)\s+(?:\w+\s+){0,2}"
    r"(?:ask|request|require|need|send|share|e-?mail|provide|collect|give|upload|submit|attach)"
    r"|\bno\s*$",
    re.I,
)
_NEGATED_AFTER = re.compile(
    r"[^.;\n]{0,40}?\b(?:not|never)\s+(?:be\s+)?(?:required|needed|requested|asked|necessary)\b",
    re.I,
)
_CLAUSE_MARK = re.compile(r"[,;:\n—(]")
WINDOW = 300  # characters read before a match, so long text stays fast


@dataclass(frozen=True)
class DocumentRequest:
    item: str  # a key of ITEM_NAMES
    quote: str


def find_document_requests(message: Message) -> list[DocumentRequest]:
    """Every kind of paper the mail asks for, once each, with a quote. Reads the subject, the
    plain and HTML bodies, hidden parts and quoted history, with look-alike letters folded."""
    original = all_text(message)
    text = original.translate(_FOLD)
    found: dict[str, DocumentRequest] = {}
    for m in _ITEMS.finditer(text):
        item = str(m.lastgroup)
        if item not in found and _is_request(text, m, item in _WITH_ASK):
            found[item] = DocumentRequest(item, quote(original, m.start(), m.end()))
    return list(found.values())


def _is_request(text: str, m: re.Match[str], needs_ask: bool) -> bool:
    before = _lead_in(text, m.start())
    if _NEGATED_BEFORE.search(_CLAUSE_MARK.split(before)[-1]):
        return False
    if _NEGATED_AFTER.match(text, m.end(), m.end() + 60):
        return False
    if not needs_ask:
        return True
    low = max(0, m.start() - 30)
    line_start = max(text.rfind("\n", low, m.start()) + 1, low)
    line_end = text.find("\n", m.end(), m.end() + 30)
    after = text[m.end() : line_end if line_end >= 0 else m.end() + 30]
    near = f"{text[line_start : m.start()]} {after}"
    return bool(_COPY.search(near) or _ASK.search(before.rpartition(";")[2]))


def _lead_in(text: str, start: int) -> str:
    """The words before a match in its own sentence; for an item in a list under a line such as
    "please share the following:", the list and that line too."""
    floor = max(0, start - WINDOW)
    begin = max(text.rfind("\n", floor, start) + 1, floor)
    header = text.rfind(":\n", floor, start)
    if header >= 0 and "\n\n" not in text[header:start]:
        begin = max(text.rfind("\n", floor, header) + 1, floor)
    stop = max(text.rfind(end, begin, start) for end in (". ", "? ", "! "))
    return text[stop + 2 if stop >= 0 else begin : start]
