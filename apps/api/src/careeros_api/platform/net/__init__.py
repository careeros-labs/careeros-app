"""Outbound HTTP. Every outside URL is fetched through safe_fetch."""

from careeros_api.platform.net.fetch import Fetched, check_link, make_client, safe_fetch, site_link

__all__ = ["Fetched", "check_link", "make_client", "safe_fetch", "site_link"]
