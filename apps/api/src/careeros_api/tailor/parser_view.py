"""CO-ATS-03 "What an ATS reads": the person's own exported Word file, read back by the same parser
that reads uploads, in reading order, with the fields and order that survived. A file that cannot
be read gets no score. It is a parse check, never a promise that an ATS will pass the resume.
"""

import re
from difflib import SequenceMatcher

from careeros_api.platform.errors import AppError
from careeros_api.profile.resume_text import DOCX, text_lines
from careeros_api.tailor.drafting import is_heading
from careeros_api.tailor.schemas import ParserViewFields, ParserViewOut

# Greenhouse cannot parse a resume file over 2.5 MB (the book, ai-design.md 5.3).
SIZE_LIMIT = 2_500_000
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_PHONE = re.compile(r"(?<![\w/])\+?\d[\d ().-]{7,}\d(?![\w/])")
_LINK = re.compile(r"https?://\S+|\b(?:www\.)?(?:linkedin|github)\.com/\S+", re.IGNORECASE)
_YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")


def read_back(source: list[str], exported: bytes) -> ParserViewOut:
    """Blocking (the parser is slow on big files): call it in a worker thread."""
    size = len(exported)
    try:
        lines = text_lines(exported, DOCX)
    except AppError:
        empty = ParserViewFields(name=None, email=None, phone=None, links=[], sections=[], dates=0)
        return ParserViewOut(
            readable=False,
            parse_score=None,
            label="Could not read this file, so there is no score",
            lines=[],
            fields=empty,
            columns=1,
            unreadable_lines=len(source),
            size_bytes=size,
            over_size_limit=size > SIZE_LIMIT,
        )
    wanted, got = fields(source), fields(lines)
    order = SequenceMatcher(a=_plain(source), b=_plain(lines), autojunk=False).ratio()
    kept = _kept(wanted, got)
    score = round(100 * (kept + order) / 2)
    read = set(_plain(lines))
    return ParserViewOut(
        readable=True,
        parse_score=score,
        label="Good" if score >= 90 else "Fair" if score >= 70 else "Check",
        lines=lines,
        fields=got,
        columns=1,  # our own files are one column of paragraphs: no tables, columns or text boxes
        unreadable_lines=sum(line not in read for line in _plain(source)),
        size_bytes=size,
        over_size_limit=size > SIZE_LIMIT,
    )


def fields(lines: list[str]) -> ParserViewFields:
    text = "\n".join(lines)
    email, phone = _EMAIL.search(text), _PHONE.search(text)
    first = lines[0].strip() if lines else ""
    named = (
        first and len(first.split()) <= 5 and not _EMAIL.search(first) and not _YEAR.search(first)
    )
    return ParserViewFields(
        name=first if named else None,
        email=email.group(0) if email else None,
        phone=phone.group(0).strip() if phone else None,
        links=[m.group(0) for m in _LINK.finditer(text)],
        sections=[line.strip() for line in lines if is_heading(line)],
        dates=len(_YEAR.findall(text)),
    )


def _kept(wanted: ParserViewFields, got: ParserViewFields) -> float:
    """The share of the source's fields that the read-back still has."""
    pairs = [
        (wanted.name, got.name),
        (wanted.email, got.email),
        (wanted.phone, got.phone),
        *((link, link if link in got.links else None) for link in wanted.links),
        *((s, s if s in got.sections else None) for s in wanted.sections),
    ]
    present = [(w, g) for w, g in pairs if w]
    found = sum(w == g for w, g in present)
    dates = min(got.dates, wanted.dates) / wanted.dates if wanted.dates else 1.0
    return (found + dates) / (len(present) + 1)


def _plain(lines: list[str]) -> list[str]:
    return [" ".join(line.split()) for line in lines if line.strip()]
