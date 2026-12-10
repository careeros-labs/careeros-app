"""Plain text out of an uploaded resume. Pure: bytes in, numbered lines out. No guessing.

A scanned PDF (only images) gives no lines; the user is told so instead of getting guessed fields.
"""

import io
import re
import zipfile
from collections.abc import Callable, Sequence

import docx
from pypdf import PageObject, PdfReader
from pypdf.errors import PdfReadError

from careeros_api.platform.errors import (
    AppError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
)
from careeros_api.platform.zipguard import checked_members

# Control characters a PDF's text layer may carry (a bell, a colour code); Word files and XML refuse
# them. Tab, line feed and carriage return stay.
_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]")
MAX_UPLOAD = 10_000_000
MAX_UNPACKED = 50_000_000  # a small DOCX that unpacks to gigabytes is refused (a "zip bomb")
MAX_PAGES = 20  # resumes are short; a hostile PDF with thousands of pages cannot stall a worker
# Work caps, checked before the slow parse: a tiny file can hold millions of empty paragraphs or
# gigabytes of page drawing. Real resumes: a few hundred paragraphs, under 100 KB of XML, under
# 200 KB of drawing per page. The caps are about 10x that.
MAX_PARAGRAPHS = 5_000
MAX_CELLS = 5_000
MAX_DOCUMENT_XML = 5_000_000
MAX_PAGE_CONTENT = 2_000_000
MAX_PDF_CONTENT = 5_000_000  # all pages together
TOO_COMPLEX = "too complex to read"
PDF = "application/pdf"
_HIDDEN_RUNS = ".//w:r[w:rPr/w:vanish[not(@w:val='0' or @w:val='false' or @w:val='off')]]"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def file_type(body: bytes) -> str:
    """Decided by the file's own first bytes, never by its name or the browser's label."""
    if body.startswith(b"%PDF-"):
        return PDF
    if body.startswith(b"PK\x03\x04") and _is_docx(body):
        return DOCX
    raise UnsupportedMediaTypeError(allowed=["PDF", "DOCX"])


def text_lines(body: bytes, kind: str) -> list[str]:
    """Blocking (parsers are slow on hostile files): call it in a worker thread."""
    if len(body) > MAX_UPLOAD:
        raise PayloadTooLargeError(limit=MAX_UPLOAD)
    raw = _guarded(_pdf_text if kind == PDF else _docx_text, body)
    lines = (" ".join(line.split()) for line in without_controls(raw).splitlines())
    return [line for line in lines if line]


def checked_file(body: bytes) -> str:
    """The file's type, after the same size, type and too-complex checks as a resume, without
    reading any of its text: for files that are only kept. Blocking: call it in a worker thread."""
    if len(body) > MAX_UPLOAD:
        raise PayloadTooLargeError(limit=MAX_UPLOAD)
    kind = file_type(body)
    _guarded(_pdf_pages if kind == PDF else _check_docx_work, body)
    return kind


def _guarded[T](read: Callable[[bytes], T], body: bytes) -> T:
    try:
        return read(body)
    except AppError:
        raise
    except Exception as exc:  # untrusted file: any parser failure is "unreadable", never a crash
        raise UnsupportedMediaTypeError(reason="unreadable file") from exc


def without_controls(text: str) -> str:
    return _CONTROLS.sub("", text)


def _is_docx(body: bytes) -> bool:
    members = checked_members(body, MAX_UNPACKED)
    return members is not None and any(m.filename == "word/document.xml" for m in members)


def _pdf_pages(body: bytes) -> Sequence[PageObject]:
    """The first pages, once the decoded size of what each draws is checked."""
    try:
        pages = PdfReader(io.BytesIO(body)).pages[:MAX_PAGES]
        total = 0
        for page in pages:
            content = page.get_contents()
            size = len(content.get_data()) if content is not None else 0
            total += size
            if size > MAX_PAGE_CONTENT or total > MAX_PDF_CONTENT:
                raise UnsupportedMediaTypeError(reason=TOO_COMPLEX)
        return pages
    except PdfReadError as exc:
        raise UnsupportedMediaTypeError(reason="unreadable PDF") from exc


def _pdf_text(body: bytes) -> str:
    pages = _pdf_pages(body)  # before extract_text works on them
    try:
        return "\n".join(page.extract_text() or "" for page in pages)
    except PdfReadError as exc:
        raise UnsupportedMediaTypeError(reason="unreadable PDF") from exc


def _check_docx_work(body: bytes) -> None:
    # Word XML may bind its namespace to any prefix (w:, x:, none), so the tag match allows any.
    with zipfile.ZipFile(io.BytesIO(body)) as archive, archive.open("word/document.xml") as part:
        xml = part.read(MAX_DOCUMENT_XML + 1)
    if (
        len(xml) > MAX_DOCUMENT_XML
        or len(re.findall(rb"<(?:[A-Za-z_][\w.-]*:)?p[\s/>]", xml)) > MAX_PARAGRAPHS
        or len(re.findall(rb"<(?:[A-Za-z_][\w.-]*:)?tc[\s/>]", xml)) > MAX_CELLS
    ):
        raise UnsupportedMediaTypeError(reason=TOO_COMPLEX)


def _docx_text(body: bytes) -> str:
    _check_docx_work(body)
    document = docx.Document(io.BytesIO(body))
    # Hidden (vanish) words are never resume lines: nobody sees them, so they are no evidence.
    for run in document.element.body.xpath(_HIDDEN_RUNS):
        run.getparent().remove(run)
    parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(parts)
