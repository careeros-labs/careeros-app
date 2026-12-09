"""Who posted a job: the employer on its own board, a staffing agency or a consulting firm.
Every answer carries its proof; with no clear sign the answer is unknown, never a guess."""

# Adapted from Job Hunter signals.py: staffing and consulting name lists, "our client" wording.
import json
import re
from functools import cache
from pathlib import Path
from typing import Any

from careeros_api.jobs.text import SENTENCES, clip

RULES_FILE = Path(__file__).resolve().parents[3] / "rules" / "org_signals.json"
_NAME_ENDINGS = {"inc", "llc", "ltd", "corp", "corporation", "co", "company", "plc", "lp"}
UNKNOWN: dict[str, Any] = {"value": "unknown"}
_REFUSAL = re.compile(r"\b(?:no|not|never|without|except|cannot)\b|n't\b", re.IGNORECASE)


def poster_kind(company: str | None, text: str, own_board: bool) -> dict[str, Any]:
    """own_board: the job came from the company's own job board (Greenhouse, Lever, Ashby)."""
    rules = _rules()
    name = company or ""
    # A name on a list or with a staffing word: the proof is the name itself, not a posting
    # sentence, so the app shows it as "known staffing firm".
    if _norm(name) in rules["staffing"] or rules["staffing_word"].search(name):
        return _fact("staffing_agency", name)
    if _norm(name) in rules["consulting"]:
        return _fact("consulting", name)
    # On its own board the company is the employer unless it calls itself an agency; a passing
    # "we use a staffing agency for payroll" does not change that.
    if quote := _said(rules["self_staffing" if own_board else "staffing_text"], text):
        return _fact("staffing_agency", quote)
    consulting_name = rules["consulting_word"].search(name)
    if (consulting_name or not own_board) and (quote := _said(rules["client_text"], text)):
        return _fact("consulting" if consulting_name else "staffing_agency", quote)
    if own_board and name:
        # A consulting firm on its own board is hiring for itself.
        return {"value": "employer", "quote": None, "source": "source_field", "confidence": 1.0}
    # shortcut: jobs come only from company boards today; port the old recruiter-term count and the
    # "link is on the company's own website" check when vendor emails or pasted links arrive.
    return UNKNOWN


def _said(pattern: re.Pattern[str], text: str) -> str | None:
    """The first sentence that states the phrase without a refusal ("We are not a staffing
    agency" says the opposite)."""
    for sentence in SENTENCES.split(text):
        if (m := pattern.search(sentence)) and not _REFUSAL.search(sentence):
            return clip(sentence.strip(), m)
    return None


def _fact(kind: str, quote: str) -> dict[str, Any]:
    return {"value": kind, "quote": quote, "source": "rules", "confidence": 0.9}


def _norm(name: str) -> str:
    words = re.sub(r"[^a-z0-9 ]+", " ", name.casefold()).split()
    while words and words[-1] in _NAME_ENDINGS:
        words.pop()
    return " ".join(words)


@cache  # the shipped file only, never per-user words, so one copy per process is safe
def _rules() -> dict[str, Any]:
    data = json.loads(RULES_FILE.read_text())

    def phrases(key: str) -> re.Pattern[str]:
        words = sorted(data[key], key=len, reverse=True)
        alternatives = "|".join(re.escape(w).replace(r"\ ", r"\s+") for w in words)
        return re.compile(rf"(?<![\w-])(?:{alternatives})(?![\w-])", re.IGNORECASE)

    return {
        "staffing": frozenset(map(_norm, data["staffing_names"])),
        "consulting": frozenset(map(_norm, data["consulting_names"])),
        "staffing_word": phrases("staffing_name_words"),
        "consulting_word": phrases("consulting_name_words"),
        "staffing_text": phrases("staffing_phrases"),
        "self_staffing": phrases("self_staffing_phrases"),
        "client_text": phrases("client_phrases"),
    }
