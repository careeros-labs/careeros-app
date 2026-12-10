"""Checks on an uploaded zip (DOCX, XLSX) before any parser opens it: a small file that unpacks
to gigabytes (a "zip bomb") is refused without unpacking anything."""

import io
import zipfile

from careeros_api.platform.errors import PayloadTooLargeError, UnsupportedMediaTypeError


def checked_members(
    body: bytes, max_unpacked: int, max_member: int | None = None
) -> list[zipfile.ZipInfo] | None:
    """The zip's members, or None when it is not a zip. 415 when its sizes lie, 413 when it
    unpacks to more than max_unpacked in all or more than max_member in one member."""
    try:
        with zipfile.ZipFile(io.BytesIO(body)) as archive:
            members = archive.infolist()
    except zipfile.BadZipFile:
        return None
    # The sizes inside a zip are written by whoever made it. Compression never makes data bigger,
    # so a member stored larger than it claims to unpack to is lying about its real size. Python's
    # zipfile never unpacks more than a member claims, so honest sizes bound the work.
    if any(m.compress_size > m.file_size + 1024 + m.file_size // 100 for m in members):
        raise UnsupportedMediaTypeError(reason="damaged or disguised file")
    if sum(m.file_size for m in members) > max_unpacked:
        raise PayloadTooLargeError(limit=max_unpacked)
    if max_member is not None and any(m.file_size > max_member for m in members):
        raise PayloadTooLargeError(limit=max_member)
    return members
