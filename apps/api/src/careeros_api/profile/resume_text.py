"""Plain text out of an uploaded resume. Pure: bytes in, numbered lines out. No guessing.

A scanned PDF (only images) gives no lines; the user is told so instead of getting guessed fields.
"""

import io
import zipfile

import docx
from pypdf import PdfReader
from pypdf.errors import PdfReadError

from careeros_api.platform.errors import PayloadTooLargeError, UnsupportedMediaTypeError

MAX_UPLOAD = 10_000_000
MAX_UNPACKED = 50_000_000  # a small DOCX that unpacks to gigabytes is refused (a "zip bomb")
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
    if len(body) > MAX_UPLOAD:
        raise PayloadTooLargeError(limit=MAX_UPLOAD)
    raw = _pdf_text(body) if kind == PDF else _docx_text(body)
    lines = (" ".join(line.split()) for line in raw.replace("\x00", "").splitlines())
    return [line for line in lines if line]


def _is_docx(body: bytes) -> bool:
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            names = archive.namelist()
            unpacked = sum(info.file_size for info in archive.infolist())
    except zipfile.BadZipFile:
        return False
    if unpacked > MAX_UNPACKED:
        raise PayloadTooLargeError(limit=MAX_UNPACKED)
    return "word/document.xml" in names


def _pdf_text(body: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(body))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    except PdfReadError as exc:
        raise UnsupportedMediaTypeError(reason="unreadable PDF") from exc


def _docx_text(body: bytes) -> str:
    document = docx.Document(io.BytesIO(body))
    parts = [paragraph.text for paragraph in document.paragraphs]
    for table in document.tables:
        for row in table.rows:
            parts.append(" | ".join(cell.text for cell in row.cells))
    return "\n".join(parts)
