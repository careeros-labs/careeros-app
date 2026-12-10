"""Compare the posting copy kept at apply time with the job now, in key fields only. Each field
is read the same way from both texts, so a reworded sentence that says the same is no change."""

import re
from typing import Any

from careeros_api.editwatch.schemas import PostingChangeField, PostingChangeOut
from careeros_api.jobs.facts import tax_terms_in
from careeros_api.jobs.pay_text import pay_in_text
from careeros_api.jobs.text import MAX_TEXT, SENTENCES, clip, sentence_with

_TERM_WORDS = {"c2c": "C2C", "w2": "W2", "1099": "1099", "w2_only": "W2 only", "no_c2c": "No C2C"}
_WORKPLACE = re.compile(r"\b(?:on[- ]?site|hybrid|remote)\b", re.IGNORECASE)
_ONSITE = re.compile(r"\bon[- ]?site\b", re.IGNORECASE)
_NEGATED = re.compile(r"\b(?:no|not|non)\b", re.IGNORECASE)
# The words the tax-term reader looks for, found the same way.
_TAX_WORD = re.compile(r"(?<!\w)(?:c2c|corp[- ]?(?:to|2)[- ]?corp|w-?2|1099)(?![\w-])", re.I)
# shortcut: the tax-term reader does Python work per mention, so only sentences naming a term are
# read, at most this many characters; a real posting has far fewer. Raise it if one ever has more.
_TERM_TEXT = 20_000

Read = tuple[Any, str | None, str | None]  # (value compared, short value shown, quote)


def _pay(title: str, text: str) -> Read:
    pay = pay_in_text(text)
    if pay is None:
        return None, None, None
    quote = sentence_with(re.compile(re.escape(pay.raw_text)), text)
    return (pay.min, pay.max, pay.currency, pay.period), pay.raw_text, quote


def _workplace(title: str, text: str) -> Read:
    """The first sentence that plainly says hybrid, onsite or remote ("No remote" says neither)."""
    for sentence in SENTENCES.split(text):
        m = _WORKPLACE.search(sentence)
        if m is None:
            continue
        if "hybrid" in sentence.casefold():
            value = "hybrid"
        elif _ONSITE.search(sentence):
            value = "onsite"
        elif _NEGATED.search(sentence):
            continue
        else:
            value = "remote"
        return value, value, clip(sentence.strip(), m)
    return None, None, None


def _term_sentences(text: str) -> str:
    kept: list[str] = []
    size = 0
    for sentence in SENTENCES.split(text):
        if _TAX_WORD.search(sentence):
            kept.append(sentence[: _TERM_TEXT - size])
            size += len(kept[-1])
            if size >= _TERM_TEXT:
                break
    return "\n".join(kept)


def _tax_terms(title: str, text: str) -> Read:
    fact = tax_terms_in(title, _term_sentences(text))
    if fact["value"] == "unknown":
        return None, None, None
    words = sorted(_TERM_WORDS.get(term, term) for term in fact["value"])
    return frozenset(fact["value"]), ", ".join(words), fact["quote"]


def _term_sentence_only_in(text: str, other: str) -> str | None:
    """The first sentence naming a tax term that the other text does not have: the one that
    changed, when a term was added to or dropped from an otherwise equal posting."""
    others = {sentence.strip() for sentence in SENTENCES.split(other)}
    for sentence in SENTENCES.split(text):
        m = _TAX_WORD.search(sentence)
        if m and sentence.strip() not in others:
            return clip(sentence.strip(), m)
    return None


_READERS: tuple[tuple[PostingChangeField, Any], ...] = (
    ("pay", _pay),
    ("workplace", _workplace),
    ("tax_terms", _tax_terms),
)


def posting_changes(
    copy: dict[str, Any] | None, title: str, text: str, status: str, *, board_paused: bool = False
) -> list[PostingChangeOut] | None:
    """None without a copy from applying. An empty text now (trimmed from an old closed job) says
    nothing about pay or terms, so only open or closed is compared then. A paused board expires
    its jobs because it could not be read, which says nothing about the posting being closed."""
    if copy is None:
        return None
    old_title, old_text = str(copy.get("title") or ""), str(copy.get("text") or "")[:MAX_TEXT]
    text = text[:MAX_TEXT]
    out = []
    if old_text.strip() and text.strip():
        for field, read in _READERS:
            before, after = read(old_title, old_text), read(title, text)
            if before[0] == after[0]:
                continue
            quotes = before[2], after[2]
            if field == "tax_terms":
                quotes = (
                    _term_sentence_only_in(old_text, text) or before[2],
                    _term_sentence_only_in(text, old_text) or after[2],
                )
            out.append(
                PostingChangeOut(
                    field=field,
                    before=before[1],
                    after=after[1],
                    before_quote=quotes[0],
                    after_quote=quotes[1],
                )
            )
    if status != "active" and not board_paused:
        out.append(
            PostingChangeOut(
                field="status", before="open", after="closed", before_quote=None, after_quote=None
            )
        )
    return out
