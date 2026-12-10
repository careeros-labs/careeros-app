"""The one cursor for every list: an opaque (sort time, id) pair, so new rows never shift a page."""

import base64
import binascii
import json
from datetime import datetime
from uuid import UUID

from careeros_api.platform.errors import InvalidCursorError

DEFAULT_LIMIT = 25
MAX_LIMIT = 100


def write_cursor(when: datetime, row_id: UUID, rank: int | None = None) -> str:
    """rank: for a list sorted by a number first (the job quality sort)."""
    data: dict[str, object] = {"t": when.isoformat(), "id": str(row_id)}
    if rank is not None:
        data["r"] = rank
    raw = json.dumps(data).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def read_cursor(cursor: str) -> tuple[datetime, UUID]:
    _, when, row_id = _read(cursor)
    return when, row_id


def read_ranked_cursor(cursor: str) -> tuple[int, datetime, UUID]:
    """A cursor written without a rank (another sort's page link) is not valid here."""
    rank, when, row_id = _read(cursor)
    if rank is None:
        raise InvalidCursorError
    return rank, when, row_id


def _read(cursor: str) -> tuple[int | None, datetime, UUID]:
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        rank = data.get("r")
        if rank is not None and (not isinstance(rank, int) or isinstance(rank, bool)):
            raise TypeError
        return rank, datetime.fromisoformat(data["t"]), UUID(data["id"])
    except (binascii.Error, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise InvalidCursorError from exc
