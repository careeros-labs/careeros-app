"""The one cursor for every list: an opaque (sort time, id) pair, so new rows never shift a page."""

import base64
import binascii
import json
from datetime import datetime
from uuid import UUID

from careeros_api.platform.errors import InvalidCursorError

DEFAULT_LIMIT = 25
MAX_LIMIT = 100


def write_cursor(when: datetime, row_id: UUID) -> str:
    raw = json.dumps({"t": when.isoformat(), "id": str(row_id)}).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def read_cursor(cursor: str) -> tuple[datetime, UUID]:
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)))
        return datetime.fromisoformat(data["t"]), UUID(data["id"])
    except (binascii.Error, ValueError, KeyError, TypeError) as exc:
        raise InvalidCursorError from exc
