"""A careers-site job page with no JobPosting data block, read as plain text.

Used only on boards an operator chose after a dry run (reader careers_page_text). A page counts as
a job only when it passes every check: one <h1> (the title), a <main> or <article> (the job, not
the site's menus), at least MIN_TEXT characters there, and a link or button that starts with
"Apply". Nothing is taken from the layout: place, pay, contract type and dates come later from the
text's own words, with quotes, or stay unknown.
"""

import re

from careeros_api.jobs.schemas import RawJob
from careeros_api.jobs.text import MAX_TEXT, drop_style_script, html_to_text

MIN_TEXT = 500  # characters; less is a list, a landing page or a closed job
MAX_TITLE = 200
MAX_BUTTONS = 2_000  # links and buttons looked at for "Apply", per page
_BUTTON_WINDOW = 200  # characters after a link or button's opening tag, for its first words
_H1 = re.compile(r"<h1\b", re.I)
# One tag with its quoted values (a class name may hold ">"); stops at the next "<", so linear.
_H1_TAG = re.compile(r"""<h1\b(?:[^<>"']|"[^"<]*"|'[^'<]*')*>""", re.I)
_CONTENT = re.compile(r"<(main|article)\b", re.I)
_BUTTON = re.compile(r"""<(?:a|button)\b(?:[^<>"']|"[^"<]*"|'[^'<]*')*>""", re.I)
_APPLY = re.compile(r"apply\b", re.I)
READ_FROM = {"read_from": "page_text"}


def posting_from_text(body: bytes, url: str) -> RawJob | None:
    """The page as a job, or None when any check fails. id and link are the page address."""
    page = drop_style_script(body[:MAX_TEXT].decode("utf-8", errors="replace"))
    lower = page.lower()
    title = _title(page, lower)
    content = _content(page, lower)
    if title is None or content is None or not _has_apply(page):
        return None
    text = html_to_text(content)
    if len(text) < MIN_TEXT:
        return None
    return RawJob(source_job_id=url, title=title, url=url, text=text, apply_url=url, raw=READ_FROM)


def _title(page: str, lower: str) -> str | None:
    """The text of the page's only <h1>."""
    if len(_H1.findall(page)) != 1:
        return None
    opened = _H1_TAG.search(page)
    if opened is None:
        return None
    end = lower.find("</h1", opened.end())
    if end < 0:
        return None
    title = " ".join(html_to_text(page[opened.end() : end]).split())
    return title if 2 <= len(title) <= MAX_TITLE else None


def _content(page: str, lower: str) -> str | None:
    """From the first <main> or <article> to its kind's last closing tag."""
    opened = _CONTENT.search(page)
    if opened is None:
        return None
    end = lower.rfind(f"</{opened[1].lower()}")
    return page[opened.start() : end] if end > opened.start() else None


def _has_apply(page: str) -> bool:
    """A link or button whose first words start with "Apply"."""
    for n, opened in enumerate(_BUTTON.finditer(page)):
        if n >= MAX_BUTTONS:
            return False
        words = html_to_text(page[opened.end() : opened.end() + _BUTTON_WINDOW])
        if _APPLY.match(words.lstrip()):
            return True
    return False
