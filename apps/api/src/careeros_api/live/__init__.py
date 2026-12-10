"""Live events: what changed, sent to the person's open pages (GET /api/v1/live)."""

from careeros_api.live.repo import publish

__all__ = ["publish"]
