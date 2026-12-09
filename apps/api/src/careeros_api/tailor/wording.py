"""Plain wording: AI-sounding words a change adds, and skills written both ways
("Amazon Web Services (AWS)") when the job names them the other way. Code only, no AI.

Adapted from the old CareerOS careeros/resume/studio.py (risk_notes, both_ways).
"""

import json
import re
from functools import cache
from pathlib import Path

RULES_FILE = Path(__file__).resolve().parents[3] / "rules" / "plain_words.json"
# A name joined to another by "/" or "-" ("UI/UX", "AWS-hosted") is left alone.
_EDGE = r"[\w/&+#-]"


@cache  # the shipped file only, so one copy per process is safe
def _rules() -> tuple[re.Pattern[str], list[tuple[str, str, re.Pattern[str], re.Pattern[str]]]]:
    data = json.loads(RULES_FILE.read_text())
    words = "|".join(map(re.escape, sorted(data["ai_words"], key=len, reverse=True)))
    pairs = []
    for short, full in data["both_ways"].items():
        # Short names keep their capitals ("ML", never "ml" for millilitres); full names do not.
        short_re = re.compile(rf"(?<![\w/&+#.-]){re.escape(short)}(?!{_EDGE})")
        spaced = r"\s+".join(map(re.escape, full.split()))
        full_re = re.compile(rf"(?<!{_EDGE}){spaced}(?!{_EDGE})", re.IGNORECASE)
        pairs.append((short, f"{full} ({short})", short_re, full_re))
    return re.compile(rf"(?<![\w-])(?:{words})(?![\w-])", re.IGNORECASE), pairs


def ai_words_added(text: str, original: str) -> list[str]:
    """The AI-sounding words in `text` that the person's own line did not use."""
    found = _rules()[0].finditer
    own = {m.group(0).casefold() for m in found(original)}
    return [w for w in dict.fromkeys(m.group(0).casefold() for m in found(text)) if w not in own]


def both_ways(line: str, job_text: str) -> tuple[str, list[str]]:
    """-> the line with each skill it names one way and the job the other way written both
    ways, and those skills' short names. A skill the line does not name is never added.
    The full name is spelled as in the rules file ("Machine Learning"), not as in the job."""
    names = []
    for short, both, short_re, full_re in _rules()[1]:
        has_short, has_full = short_re.search(line), full_re.search(line)
        if has_short and has_full:
            continue
        mine, other = (has_short, full_re) if has_short else (has_full, short_re)
        if mine and other.search(job_text):
            line = line[: mine.start()] + both + line[mine.end() :]
            names.append(short)
    return line, names
