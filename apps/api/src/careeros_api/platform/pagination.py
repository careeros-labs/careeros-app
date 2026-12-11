"""The one cursor for every list: an opaque (sort time, id) pair, so new rows never shift a page."""

import base64
import binascii
import json
from datetime import datetime
from uuid import UUID

from careeros_api.platform.errors import InvalidCursorError

DEFAULT_LIMIT = 25
MAX_LIMIT = 100
MAX_SHOWN = 10_000  # a page link claiming more rows before it is not believed


def write_cursor(
    when: datetime,
    row_id: UUID,
    rank: int | None = None,
    shown: int | None = None,
    ranked_by: str | None = None,
) -> str:
    """rank: for a list sorted by a number first (the job quality and match sorts), and ranked_by
    names that number; shown: how many rows came before the next page, so its rows know their
    place in the list."""
    data: dict[str, object] = {"t": when.isoformat(), "id": str(row_id)}
    if rank is not None:
        data["r"] = rank
    if ranked_by is not None:
        data["by"] = ranked_by
    if shown is not None:
        data["n"] = shown
    raw = json.dumps(data).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def read_cursor(cursor: str) -> tuple[datetime, UUID]:
    _, when, row_id = _read(cursor)
    return when, row_id


def read_ranked_cursor(cursor: str, ranked_by: str | None = None) -> tuple[int, datetime, UUID]:
    """A cursor written without a rank, or ranked by another number (another sort's page link),
    is not valid here."""
    rank, when, row_id = _read(cursor)
    if rank is None or _by(cursor) != ranked_by:
        raise InvalidCursorError
    return rank, when, row_id


def shown_before(cursor: str) -> int | None:
    """The rows before this page; None for a link written before it was kept."""
    try:
        shown = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))).get("n")
    except binascii.Error, ValueError, AttributeError:
        return None
    believable = isinstance(shown, int) and not isinstance(shown, bool) and 0 <= shown <= MAX_SHOWN
    return shown if believable else None


def _by(cursor: str) -> object:
    return json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))).get("by")


def _read(cursor: str) -> tuple[int | None, datetime, UUID]:
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        rank = data.get("r")
        if rank is not None and (not isinstance(rank, int) or isinstance(rank, bool)):
            raise TypeError
        return rank, datetime.fromisoformat(data["t"]), UUID(data["id"])
    except (binascii.Error, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise InvalidCursorError from exc
