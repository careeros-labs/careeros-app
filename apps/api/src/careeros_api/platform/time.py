"""Time helpers shared by modules: the request's IANA time zone."""

from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AfterValidator, StringConstraints


def _zone(name: str) -> str:
    """An IANA time zone name such as America/Chicago."""
    try:
        ZoneInfo(name)
    except ZoneInfoNotFoundError, ValueError:  # ValueError: a path such as ../../etc/passwd
        raise ValueError("not a known time zone, e.g. America/Chicago") from None
    return name


TimeZone = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=64), AfterValidator(_zone)
]
