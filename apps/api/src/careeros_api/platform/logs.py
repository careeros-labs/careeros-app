"""Logging rules that keep secrets out of the logs."""

import logging


class DropQueryStrings(logging.Filter):
    """Some addresses carry a token in the query string (one-click unsubscribe), so the access
    log keeps only the path: "POST /x?token=ab12" becomes "POST /x"."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        # uvicorn's access record: (client, method, path with query, http version, status)
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str):
            record.args = (*args[:2], args[2].split("?", 1)[0], *args[3:])
        return True


def drop_query_strings() -> None:
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, DropQueryStrings) for f in access.filters):
        access.addFilter(DropQueryStrings())
