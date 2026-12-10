"""A resume that is tiny on disk but huge to parse is refused fast, before the slow parser runs."""

import io
import time
import zipfile
import zlib

import pytest

from careeros_api.platform.errors import UnsupportedMediaTypeError
from careeros_api.profile.resume_text import DOCX, PDF, text_lines
from tests.support.files import docx_with


def many_paragraphs_docx(count: int, tag: bytes = b"<w:p/>") -> bytes:
    real = docx_with(["Ravi Kumar"], [["k", "v"]])
    with zipfile.ZipFile(io.BytesIO(real)) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    parts["word/document.xml"] = parts["word/document.xml"].replace(
        b"<w:body>", b"<w:body>" + tag * count, 1
    )
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def pdf_with_streams(*streams: bytes) -> bytes:
    """A PDF with one page per stream; each stream is stored compressed (small file)."""
    kids = " ".join(f"{3 + 2 * i} 0 R" for i in range(len(streams)))
    font = 3 + 2 * len(streams)
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>"]
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {len(streams)} >>".encode())
    for i, stream in enumerate(streams):
        packed = zlib.compress(stream)
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents {4 + 2 * i} 0 R"
            f" /Resources << /Font << /F1 {font} 0 R >> >> >>".encode()
        )
        objects.append(
            f"<< /Length {len(packed)} /Filter /FlateDecode >>\nstream\n".encode()
            + packed
            + b"\nendstream"
        )
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n".encode() + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(out)


def refused_quickly(body: bytes, kind: str) -> UnsupportedMediaTypeError:
    best = 99.0
    for _ in range(3):  # the best of 3: CI machines are noisy
        start = time.process_time()
        with pytest.raises(UnsupportedMediaTypeError) as caught:
            text_lines(body, kind)
        best = min(best, time.process_time() - start)
    assert best < 2
    assert caught.value.details["reason"] == "too complex to read"
    return caught.value


def test_a_docx_with_a_flood_of_empty_paragraphs_is_refused_fast() -> None:
    refused_quickly(many_paragraphs_docx(300_000), DOCX)


def test_a_docx_with_another_namespace_prefix_is_counted_too() -> None:
    # Word XML may bind the w namespace to any prefix; x: here instead of w:.
    real = many_paragraphs_docx(1)
    with zipfile.ZipFile(io.BytesIO(real)) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    xml = parts["word/document.xml"]
    xml = xml.replace(b"xmlns:w=", b"xmlns:x=").replace(b"<w:", b"<x:").replace(b"</w:", b"</x:")
    parts["word/document.xml"] = xml.replace(b"<x:body>", b"<x:body>" + b"<x:p/>" * 300_000, 1)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    refused_quickly(buffer.getvalue(), DOCX)


def test_a_docx_with_a_flood_of_table_cells_is_refused_fast() -> None:
    refused_quickly(many_paragraphs_docx(300_000, b"<w:tc/>"), DOCX)


def test_a_docx_whose_document_part_is_huge_is_refused_fast() -> None:
    refused_quickly(many_paragraphs_docx(1, b"<!-- " + b"x" * 6_000_000 + b" -->"), DOCX)


def test_a_pdf_page_with_a_huge_content_stream_is_refused_fast() -> None:
    page = b"BT /F1 11 Tf 50 700 Td (x) Tj ET\n" * 100_000  # about 3 MB once decoded
    assert len(zlib.compress(page)) < 100_000
    refused_quickly(pdf_with_streams(page), PDF)


def test_a_pdf_whose_pages_together_are_too_big_is_refused_fast() -> None:
    page = b"q Q\n" * 400_000  # 1.6 MB each: fine alone, 20 of them are not
    refused_quickly(pdf_with_streams(*[page] * 20), PDF)


def test_a_normal_docx_still_parses() -> None:
    body = docx_with(["Ravi Kumar", "Data Engineer", "- Wrote SQL"], [["Skills", "Python, SQL"]])
    assert text_lines(body, DOCX) == [
        "Ravi Kumar",
        "Data Engineer",
        "- Wrote SQL",
        "Skills | Python, SQL",
    ]


def test_a_normal_two_page_pdf_still_parses() -> None:
    first = b"BT /F1 11 Tf 50 700 Td (Ravi Kumar) Tj ET\n"
    second = b"BT /F1 11 Tf 50 700 Td (Data Engineer) Tj ET\n"
    assert text_lines(pdf_with_streams(first, second), PDF) == ["Ravi Kumar", "Data Engineer"]
