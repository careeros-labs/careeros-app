"""Plain text out of an uploaded resume. Pure: bytes in, numbered lines out. No guessing.

A scanned PDF (only images) gives no lines; the user is told so instead of getting guessed fields.
"""

import io
import re
import zipfile

import docx
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from careeros_api.platform.errors import (
    AppError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
)

# Control characters a PDF's text layer may carry (a bell, a colour code); Word files and XML refuse
# them. Tab, line feed and carriage return stay.
_CONTROLS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ufffe\uffff]")
MAX_UPLOAD = 10_000_000
MAX_UNPACKED = 50_000_000  # a small DOCX that unpacks to gigabytes is refused (a "zip bomb")
MAX_PAGES = 20  # resumes are short; a hostile PDF with thousands of pages cannot stall a worker
PDF = "application/pdf"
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
    try:
        raw = _pdf_text(body) if kind == PDF else _docx_text(body)
    except AppError:
        raise
    except Exception as exc:  # untrusted file: any parser failure is "unreadable", never a crash
        raise UnsupportedMediaTypeError(reason="unreadable file") from exc
    lines = (" ".join(line.split()) for line in without_controls(raw).splitlines())
    return [line for line in lines if line]


def without_controls(text: str) -> str:
    return _CONTROLS.sub("", text)


def _is_docx(body: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            members = archive.infolist()
    except zipfile.BadZipFile:
        return False
    # The sizes inside a zip are written by whoever made it. Compression never makes data bigger,
    # so a member stored larger than it claims to unpack to is lying about its real size.
    if any(m.compress_size > m.file_size + 1024 + m.file_size // 100 for m in members):
        raise UnsupportedMediaTypeError(reason="damaged or disguised file")
    if sum(m.file_size for m in members) > MAX_UNPACKED:
        raise PayloadTooLargeError(limit=MAX_UNPACKED)
    return any(m.filename == "word/document.xml" for m in members)


def _pdf_text(body: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(body))
        pages = reader.pages[:MAX_PAGES]
        return "\n".join(page.extract_text() or "" for page in pages)
    except PdfReadError as exc:
        raise UnsupportedMediaTypeError(reason="unreadable PDF") from exc


def _docx_text(body: bytes) -> str:
    document = docx.Document(io.BytesIO(body))
    parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(parts)
