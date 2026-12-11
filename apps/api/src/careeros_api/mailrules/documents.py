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
    "documents": "documents",
}
# These are nothing but personal identifiers: any mention counts unless it is negated.
_ALWAYS = {
    "ssn": r"\blast (?:4|four)(?: digits)?(?: of)?(?: (?:your|the))? (?:ssn|social)\b"
    r"|\b(?:s\.?\s?s\.?\s?n|itin)\b|\bsocial security(?: number| no\.?| card)?\b(?! admin)"
    r"|\bsoc\.?\s?sec\b|\byour social\b(?!\s+(?:media|profiles?|links?|handles?|accounts?"
    r"|network\w*|security admin\w*))",
    "date_of_birth": r"\b(?:date of birth|birth ?date|d\.?o\.?b)\b",
    "i94": r"\bi[-\s]?94\b",
    "i797": r"\bi[-\s]?797[a-c]?\b",
    "bank": r"\bbank (?:acc(?:oun)?t|acct|a/c|details|info\w*|statements?)\b"
    r"|\brouting (?:number|no\b|#)|\bvoid(?:ed)? (?:check|cheque)\b"
    r"|\bdirect deposit (?:form|details|info\w*)\b",
    # "a copy of your documents", "your identity papers": no named paper, still a request.
    "documents": r"\b(?:cop(?:y|ies)|scans?|photos?) of (?:all )?(?:of )?(?:your|the) (?:(?:id|"
    r"identity|immigration|personal|legal) )?(?:documents?|papers)\b"
    r"|\b(?:your|the) (?:identity|immigration) (?:documents?|papers)\b",
    "a_number": r"\b(?:a-?number|alien (?:registration )?number|uscis (?:number|#))",
}
# These words also name a status or a requirement, so they count only with an ask ("send",
# "share") in the same sentence or a copy word ("copy", "scan", "number") next to them.
_WITH_ASK = {
    "passport": r"\bpass ?ports?\b",
    "visa": r"\b(?:visas?(?!\s*(?:status|sponsor\w*|types?|transfer|details))|work permit"
    r"|work authori[sz]ation|i-?20)\b",
    "green_card": r"\b(?:green[\s-]?card|gc)\b(?!\s*(?:holders?|status|-?ead))",
    "ead": r"\bead\b(?!\s*(?:holders?|status))",
    "id_card": r"\b(?:driver[\u2019']?s?|driving) licen[cs]es?\b|\byour\s+dl\b"
    r"|\bdl\b(?=\s*(?:cop|scan|photo|number|#))"
    r"|\b(?:state|photo|government)[- ]?(?:issued )?(?:photo )?id\b|\bid (?:card|proof)\b"
    r"|\b(?:copy|photo|scan|picture|image) of (?:your |a |the )?(?:photo id|id"
    r"|(?:driver[\u2019']?s?|driving) licen[cs]e|licen[cs]e)\b",
}
_ITEMS = re.compile(
    "|".join(f"(?P<{name}>{pattern})" for name, pattern in (_ALWAYS | _WITH_ASK).items()), re.I
)
_ASK = re.compile(
    r"\b(?:send|share|provide|upload|attach|e-?mail|submit|forward|text (?:me|us)|reply with"
    r"|furnish|give us|need your|needs your|require your)\b",
    re.I,
)
_COPY = re.compile(
    r"\b(?:cop(?:y|ies)|scan(?:ned|s)?|photos?|pictures?|images?|front and back|pdf|numbers?"
    r"|documents?|details)\b|#",
    re.I,
)
# A negation counts only when it governs the ask itself ("we do not need your SSN", "never
# ask for", "no need to send"). "Don't forget to send" and "don't hesitate to share" are asks.
_NEGATED_ASK = re.compile(
    r"(?:\bnever|\bnot|n[\u2019']t|\bno need to)\s+(?:(?:ever|even|really)\s+)?"
    r"(?:ask|request|require|need|want|send|share|e-?mail|provide|collect|give|upload|submit"
    r"|attach|store|keep)\w*(?:\s+for)?\b",
    re.I,
)
_FRESH_CLAUSE = re.compile(r"\b(?:but|please|instead|then|just|only)\b", re.I)
_NO_BEFORE = re.compile(r"\bno\s*$", re.I)
_NEGATED_AFTER = re.compile(
    r"(?:\s+(?:numbers?|cop(?:y|ies)|cards?|details))?\s*(?::|is|are|was|will be)?\s*"
    r"(?:not|never)\s+(?:be\s+)?(?:required|needed|requested|asked|necessary)\b",
    re.I,
)
# A "no" about one channel or time ("not by email", "not yet") is no "no" at all.
_CHANNEL_OR_TIME = re.compile(
    r"\b(?:by|via|over|through|in|on|at|to)\s+(?:the\s+|our\s+|this\s+)?(?:e-?mail|mail|phone"
    r"|text|sms|chat|whatsapp|portal|link|person|interview|office)\b|\b(?:now|yet|today|tonight"
    r"|instead|later|right away|for now|at this (?:time|stage|point)|until|before)\b",
    re.I,
)
_ASK_AGAIN = re.compile(
    r"\b(?:upload|bring|provide|submit|attach|send|share|e-?mail|forward|fax|text)\b"
    r"|\b(?:is|are|will be) (?:needed|required)\b|\bwill need\b"
    r"|\b(?:needed|required) (?:on|at|by|before)\b",
    re.I,
)
_SENTENCE_STOP = re.compile(r"[.?!](?:\s|$)|\n")
_CLAUSE_MARK = re.compile(r"[,;:\n(]|\s-\s")
_SENTENCE_END = re.compile(r"[.?!](?:\s|$)|[;\n]")
# Look-alike letters, every dash and every no-break space read as their plain forms, one
# letter for one, so a quote found in the folded text sits at the same place.
_NORMAL: dict[int, int | str] = {
    **_FOLD,
    **{ord(c): "-" for c in "\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe58\ufe63\uff0d"},
    **{ord(c): " " for c in "\u00a0\u2007\u202f"},
}
WINDOW = 300  # characters read before a match, so long text stays fast


@dataclass(frozen=True)
class DocumentRequest:
    item: str  # a key of ITEM_NAMES
    quote: str


def find_document_requests(message: Message) -> list[DocumentRequest]:
    """Every kind of paper the mail asks for, once each, with a quote. Reads the subject, the
    plain and HTML bodies, hidden parts and quoted history, with look-alike letters folded."""
    return _scan(message)[0]


def find_document_mentions(message: Message) -> list[DocumentRequest]:
    """Every kind of paper the mail names at all, asked for or not ("we never ask for your
    SSN" names it too). A status word alone ("Visa: USC/GC") is not a mention of a paper."""
    return _scan(message)[1]


# Words that name a work status as often as a paper: a mention only with an ask or a copy word.
_STATUS_WORDS = frozenset({"visa", "green_card", "ead"})


def _scan(message: Message) -> tuple[list[DocumentRequest], list[DocumentRequest]]:
    original = all_text(message)
    text = original.translate(_NORMAL)
    requests: dict[str, DocumentRequest] = {}
    mentions: dict[str, DocumentRequest] = {}
    for m in _ITEMS.finditer(text):
        item = str(m.lastgroup)
        if item in requests:
            continue
        before = _lead_in(text, m.start())
        asked = item in _ALWAYS or _asked_for(text, m, before)
        found = DocumentRequest(item, quote(original, m.start(), m.end()))
        if asked or item not in _STATUS_WORDS:
            mentions.setdefault(item, found)
        if asked and not _cancelled(text, m, before):
            requests[item] = found
    return list(requests.values()), list(mentions.values())


def _cancelled(text: str, m: re.Match[str], before: str) -> bool:
    negated = _negated(_CLAUSE_MARK.split(before)[-1]) or _NEGATED_AFTER.match(text, m.end())
    return bool(negated) and not _asked_again(text, m, before)


def _asked_for(text: str, m: re.Match[str], before: str) -> bool:
    """An ask word in the sentence, or a copy word next to the item."""
    low = max(0, m.start() - 30)
    line_start = max(text.rfind("\n", low, m.start()) + 1, low)
    line_end = text.find("\n", m.end(), m.end() + 30)
    after = text[m.end() : line_end if line_end >= 0 else m.end() + 30]
    near = f"{text[line_start : m.start()]} {after}"
    end = _SENTENCE_END.search(text, m.end(), m.end() + 80)
    rest = text[m.end() : end.start() if end else m.end() + 80]
    return bool(_COPY.search(near) or _ASK.search(before.rpartition(";")[2]) or _ASK.search(rest))


def _asked_again(text: str, m: re.Match[str], before: str) -> bool:
    """A negated ask still counts when its sentence names a channel or a time ("not by email",
    "not yet"), or when the rest of that sentence or the next one asks again."""
    first = _SENTENCE_STOP.search(text, m.end(), m.end() + WINDOW)
    end = first.end() if first else min(len(text), m.end() + WINDOW)
    second = _SENTENCE_STOP.search(text, end, end + WINDOW)
    stop = second.end() if second else min(len(text), end + WINDOW)
    sentence = before + text[m.start() : end]
    return bool(_CHANNEL_OR_TIME.search(sentence) or _ASK_AGAIN.search(text, m.end(), stop))


def _negated(clause: str) -> bool:
    """True only when a negation governs the ask whose object is this item, with at most a few
    words between them and no new clause ("never share your SSN, but please send your DOB")."""
    if _NO_BEFORE.search(clause):
        return True
    asks = list(_NEGATED_ASK.finditer(clause))
    if not asks:
        return False
    gap = clause[asks[-1].end() :]
    return len(gap.split()) <= 6 and not _FRESH_CLAUSE.search(gap) and not _ASK.search(gap)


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
