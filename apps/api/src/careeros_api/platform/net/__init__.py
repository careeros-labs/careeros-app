"""Outbound HTTP. Every outside URL is fetched through safe_fetch."""

from careeros_api.platform.net.fetch import Fetched, make_client, safe_fetch

__all__ = ["Fetched", "make_client", "safe_fetch"]
