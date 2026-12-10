"""Small resume files built in code, so tests never need real people's documents."""

import io
import zipfile
import zlib

import docx


def pdf_with_lines(*lines: str, x: int = 50) -> bytes:
    """A valid one-page PDF whose text is the given lines (Helvetica, one line each), starting
    `x` points from the left edge (a negative x puts the text off the page)."""
    text = "".join(
        f"BT /F1 11 Tf {x} {760 - 16 * i} Td ({line}) Tj ET\n" for i, line in enumerate(lines)
    )
    stream = text.encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"endstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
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


def docx_with(paragraphs: list[str], table: list[list[str]]) -> bytes:
    document = docx.Document()
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    grid = document.add_table(rows=len(table), cols=len(table[0]))
    for r, row in enumerate(table):
        for c, cell in enumerate(row):
            grid.cell(r, c).text = cell
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def zip_bomb() -> bytes:
    """Looks like a DOCX, is a few KB, and unpacks to 60 MB of zeros."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("word/document.xml", b"\0" * 60_000_000)
    return buffer.getvalue()


def _zip(member: str, data: bytes) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(member, data)
    return buffer.getvalue()


def broken_docx() -> bytes:
    return _zip("word/document.xml", b"<w:document><w:body><w:p>")


def billion_laughs_docx() -> bytes:
    entities = "".join(
        f'<!ENTITY l{i} "&l{i - 1};&l{i - 1};&l{i - 1};&l{i - 1};">' for i in range(1, 10)
    )
    xml = f'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY l0 "ha">{entities}]><d>&l9;</d>'
    return _zip("word/document.xml", xml.encode())


def entity_docx() -> bytes:
    """A valid DOCX whose text uses an XML entity; the entity must not be expanded."""
    real = docx_with(["A&x;B"], [["k", "v"]])
    with zipfile.ZipFile(io.BytesIO(real)) as archive:
        parts = {name: archive.read(name) for name in archive.namelist()}
    document = parts["word/document.xml"].decode()
    document = document.replace("A&amp;x;B", "A&x;B").replace(
        "<w:document", '<!DOCTYPE w:document [<!ENTITY x "SECRET">]><w:document', 1
    )
    parts["word/document.xml"] = document.encode()
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in parts.items():
            archive.writestr(name, data)
    return buffer.getvalue()


def lying_size_docx() -> bytes:
    """2 MB of text whose zip headers claim it unpacks to only 10 bytes."""
    body = bytearray(_zip("word/document.xml", b"a" * 2_000_000))
    for signature, size_at in ((b"PK\x03\x04", 22), (b"PK\x01\x02", 24)):
        start = body.find(signature)
        body[start + size_at : start + size_at + 4] = (10).to_bytes(4, "little")
    return bytes(body)


def flate_bomb_pdf() -> bytes:
    """A small PDF whose page stream inflates to 200 MB of zeros (built in chunks, kept small)."""
    packer = zlib.compressobj(9)
    stream = b"".join(packer.compress(b"\0" * 1_000_000) for _ in range(200)) + packer.flush()
    page = pdf_with_lines("x")
    old = page[page.index(b"<< /Length") : page.index(b"endstream") + len(b"endstream")]
    new = (
        b"<< /Length "
        + str(len(stream)).encode()
        + b" /Filter /FlateDecode >>\nstream\n"
        + stream
        + b"\nendstream"
    )
    return page.replace(old, new)
