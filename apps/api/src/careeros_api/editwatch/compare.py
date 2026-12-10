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


def _term_sentences(text: str) -> list[str]:
    kept: list[str] = []
    size = 0
    for sentence in SENTENCES.split(text):
        if _TAX_WORD.search(sentence):
            kept.append(sentence[: _TERM_TEXT - size])
            size += len(kept[-1])
            if size >= _TERM_TEXT:
                break
    return kept


def _tax_terms(title: str, text: str) -> Read:
    fact = tax_terms_in(title, "\n".join(_term_sentences(text)))
    if fact["value"] == "unknown":
        return None, None, None
    words = sorted(_TERM_WORDS.get(term, term) for term in fact["value"])
    return frozenset(fact["value"]), ", ".join(words), fact["quote"]


def _term_readings(text: str) -> list[tuple[Any, str]]:
    """(terms, sentence) for each sentence that by itself says something about tax terms."""
    readings = (
        (tax_terms_in("", sentence)["value"], sentence) for sentence in _term_sentences(text)
    )
    return [(frozenset(value), sentence) for value, sentence in readings if value != "unknown"]


def _changed_term_sentence(
    mine: list[tuple[Any, str]], theirs: list[tuple[Any, str]]
) -> str | None:
    """The first sentence whose own terms no sentence of the other text says: the one that
    changed ("C2C welcome." -> "C2C not accepted."), not an unchanged "Rate $70 on W2."."""
    said = {terms for terms, _ in theirs}
    for terms, sentence in mine:
        if terms not in said:
            return clip(sentence.strip(), _TAX_WORD.search(sentence))
    return None


_READERS: tuple[tuple[PostingChangeField, Any], ...] = (
    ("pay", _pay),
    ("workplace", _workplace),
    ("tax_terms", _tax_terms),
)


def posting_changes(
    copy: dict[str, Any] | None,
    title: str,
    text: str,
    status: str,
    *,
    board_unchecked: bool = False,
) -> list[PostingChangeOut] | None:
    """None without a copy from applying. An empty text now (trimmed from an old closed job) says
    nothing about pay or terms, so only open or closed is compared then. board_unchecked: no good
    read of the board showed the job gone (a paused board expires its jobs because reads failed),
    so an expired job is not called closed."""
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
            if field == "tax_terms":  # a side that states no terms has nothing to quote
                old_terms, new_terms = _term_readings(old_text), _term_readings(text)
                quotes = (
                    None
                    if before[0] is None
                    else _changed_term_sentence(old_terms, new_terms) or before[2],
                    None
                    if after[0] is None
                    else _changed_term_sentence(new_terms, old_terms) or after[2],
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
    if status != "active" and not board_unchecked:
        out.append(
            PostingChangeOut(
                field="status", before="open", after="closed", before_quote=None, after_quote=None
            )
        )
    return out
