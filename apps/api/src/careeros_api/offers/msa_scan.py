"""CO-CTR-08: finds risky words in contract text the person pastes. Fixed word patterns, no AI, so
there is no AI cost; nothing is stored. It only points at words: it never says a clause is fair,
unfair or legal."""

import re

from careeros_api.offers.schemas import ScanHit, ScanOut

NOTE = (
    "Words found by a fixed list, not a reading of the contract and not legal advice. A missing "
    "word does not mean a clause is absent. If a term is unclear, ask a lawyer before you sign."
)
EXCERPT_CHARS = 60
MAX_EXCERPTS = 3
# key, plain label, pattern. "net 600" must not match net 60, so numbers end at a word edge.
_WORDS: tuple[tuple[str, str, str], ...] = (
    ("pay_when_paid", "Pay when paid",
     r"pay[- ]when[- ]paid|pay[- ]if[- ]paid|paid\s+(?:only\s+)?(?:after|when|once)\s+"
     r"(?:the\s+)?client\s+pays"),
    ("net_60", "Net 60 payment", r"\bnet[- ]?(?:60|75|90|120)\b"),
    ("non_solicit", "Non-solicit", r"non[- ]?solicit\w*"),
    ("non_compete", "Non-compete", r"non[- ]?compet\w*|covenant\s+not\s+to\s+compete"),
    ("liquidated_damages", "Liquidated damages", r"liquidated\s+damages"),
    ("right_to_hire_fee", "Right-to-hire fee",
     r"right[- ]to[- ]hire|conversion\s+fee|placement\s+fee|buy[- ]?out\s+fee"),
    ("auto_renew", "Renews by itself", r"auto[- ]?renew\w*|automatically\s+renew\w*"),
    ("termination_notice", "Ending the contract (notice)",
     r"terminat\w*\s+(?:\w+\s+){0,6}?notice|notice\s+of\s+termination|\bat[- ]will\b"),
)  # fmt: skip
_COMPILED = tuple((k, label, re.compile(p, re.IGNORECASE)) for k, label, p in _WORDS)


def scan(text: str) -> ScanOut:
    hits = []
    for key, label, pattern in _COMPILED:
        found = list(pattern.finditer(text))
        if not found:
            continue
        excerpts = [
            " ".join(text[max(0, m.start() - EXCERPT_CHARS) : m.end() + EXCERPT_CHARS].split())
            for m in found[:MAX_EXCERPTS]
        ]
        hits.append(ScanHit(key=key, label=label, count=len(found), excerpts=excerpts))
    return ScanOut(hits=hits, note=NOTE, ai_used=False)
