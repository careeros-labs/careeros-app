"""Optional If-Match versions: a change sent with an old version is refused, one sent with none is
taken as before. shortcut: optional so older clients keep working; making it required is a
breaking API change that needs both founders."""

import re
from typing import Annotated

from fastapi import Header

from careeros_api.platform.errors import ConflictError, InvalidVersionError

IfMatch = Annotated[
    str | None,
    Header(
        alias="If-Match",
        max_length=20,
        description='The ETag you loaded, e.g. "3"; an older one gives 409. Optional for now.',
    ),
]


_TAG = re.compile(r"[0-9]{1,9}")


def wanted_version(if_match: str | None) -> int | None:
    """Reads "3", W/"3" or 3; None when the header was not sent."""
    if if_match is None:
        return None
    tag = if_match.strip().removeprefix("W/").strip('"')
    # Plain ASCII digits only: str.isdigit() also accepts "²" or "٣", which int() then refuses.
    # Nine digits at most, so it always fits the database's int.
    if not _TAG.fullmatch(tag):
        raise InvalidVersionError
    return int(tag)


def required_version(if_match: str) -> int:
    """Like wanted_version, for routes where If-Match must be sent."""
    version = wanted_version(if_match)
    if version is None:
        raise InvalidVersionError
    return version


def check_version(wanted: int | None, current: int) -> None:
    if wanted is not None and wanted != current:
        raise ConflictError
