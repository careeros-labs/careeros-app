import html
import re

MAX_TEXT = 400_000  # characters kept from one untrusted text before any regex work

# <[^<>]*> stops each tag at the next "<", so text full of "<" costs linear time, not quadratic.
SENTENCES = re.compile(r"(?<=[.!?])\s+|\n")
QUOTE_MAX = 240
_TAG = re.compile(r"<[^<>]*>")
# A tag whose quoted attribute values may hold ">" (class="[&>svg]:size-3.5"). A quoted value
# cannot hold "<", so this too stops at the next "<"; a tag it cannot close is left to _TAG.
_QUOTED_TAG = re.compile(r"""<(?:[^<>"']|"[^"<]*"|'[^'<]*')*>""")
_BLOCK_END = re.compile(r"</(p|div|li|h[1-6]|tr)>|<br\s*/?>", re.IGNORECASE)
_SPACES = re.compile(r"[ \t\r\f\v]+")
_BLANK_LINES = re.compile(r"\n\s*\n+")
_STYLE_OPEN = re.compile(r"<(style|script)\b", re.IGNORECASE)


def safe_text(value: str) -> str:
    """Postgres refuses NUL bytes and broken surrogates, so untrusted text loses them."""
    return value.replace("\x00", "").encode("utf-8", "ignore").decode("utf-8")


def html_to_text(value: str | None) -> str:
    """Plain text from HTML that may itself be HTML-escaped (Greenhouse sends it that way)."""
    text = html.unescape(str(value or "")[:MAX_TEXT])
    text = _BLOCK_END.sub("\n", text)
    text = html.unescape(_TAG.sub(" ", _QUOTED_TAG.sub(" ", text)))
    lines = (_SPACES.sub(" ", line).strip() for line in text.split("\n"))
    return _BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()


def drop_style_script(text: str) -> str:
    """Remove closed <style> and <script> blocks in linear time: once one kind has no closing tag
    left, its later openers are skipped instead of searched to the end again.
    Ported from the old CareerOS careeros/inbox/intake.py."""
    out: list[str] = []
    pos, unclosed = 0, set[str]()
    for start in _STYLE_OPEN.finditer(text):
        kind = start[1].casefold()
        if start.start() < pos or kind in unclosed:
            continue
        end = re.compile(rf"</{kind}\s*>", re.IGNORECASE).search(text, start.end())
        if not end:
            unclosed.add(kind)
            continue
        out.append(text[pos : start.start()] + " ")
        pos = end.end()
    return "".join(out) + text[pos:]


def clip(sentence: str, m: re.Match[str] | None) -> str:
    """The sentence as a quote, or a window around the match when the sentence is very long."""
    if len(sentence) <= QUOTE_MAX or m is None:
        return sentence
    start = max(0, m.start() - QUOTE_MAX // 2)
    return sentence[start : start + QUOTE_MAX].strip()


def any_phrase(words: list[str]) -> re.Pattern[str]:
    """One case-blind pattern that finds any of these words or phrases as whole words."""
    alternatives = "|".join(
        re.escape(w).replace(r"\ ", r"\s+") for w in sorted(words, key=len, reverse=True)
    )
    return re.compile(rf"(?<![\w-])(?:{alternatives})(?![\w-])", re.IGNORECASE)


def sentence_with(pattern: re.Pattern[str], text: str) -> str | None:
    """The first sentence of text that matches pattern, as a quote."""
    for sentence in SENTENCES.split(text):
        if m := pattern.search(sentence):
            return clip(sentence.strip(), m)
    return None
