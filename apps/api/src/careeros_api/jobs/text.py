import html
import re

MAX_TEXT = 400_000  # characters kept from one untrusted text before any regex work

# <[^<>]*> stops each tag at the next "<", so text full of "<" costs linear time, not quadratic.
_TAG = re.compile(r"<[^<>]*>")
_BLOCK_END = re.compile(r"</(p|div|li|h[1-6]|tr)>|<br\s*/?>", re.IGNORECASE)
_SPACES = re.compile(r"[ \t\r\f\v]+")
_BLANK_LINES = re.compile(r"\n\s*\n+")


def html_to_text(value: str | None) -> str:
    """Plain text from HTML that may itself be HTML-escaped (Greenhouse sends it that way)."""
    text = html.unescape(str(value or "")[:MAX_TEXT])
    text = _BLOCK_END.sub("\n", text)
    text = html.unescape(_TAG.sub(" ", text))
    lines = (_SPACES.sub(" ", line).strip() for line in text.split("\n"))
    return _BLANK_LINES.sub("\n\n", "\n".join(lines)).strip()
