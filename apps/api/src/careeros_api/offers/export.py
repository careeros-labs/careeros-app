"""The money part of "Download everything": RTRs, vendors, offers, contracts (with terms,
timesheets and what files they hold) and invoices, read through each module's own functions so
sealed text is opened."""

from collections.abc import Awaitable, Callable
from typing import Any, Protocol

from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.network import service as vendors
from careeros_api.offers import contract_files, contracts, invoices, service, terms, timesheets
from careeros_api.platform.crypto import Kek
from careeros_api.platform.pagination import MAX_LIMIT
from careeros_api.rtr import service as rtr


class _Page(Protocol):
    @property
    def items(self) -> list[Any]: ...
    @property
    def next_cursor(self) -> str | None: ...


async def _all(fetch: Callable[[str | None], Awaitable[_Page]]) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    cursor = None
    while True:
        page = await fetch(cursor)
        found += [item.model_dump(mode="json") for item in page.items]
        if page.next_cursor is None:
            return found
        cursor = page.next_cursor


async def export_money(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> dict[str, Any]:
    deals = await _all(lambda c: contracts.list_contracts(pool, who, c, MAX_LIMIT))
    for deal in deals:
        deal["terms"] = (await terms.get_terms(pool, who, deal["id"])).model_dump(mode="json")
        sheets = await timesheets.list_for(pool, who, deal["id"])
        deal["timesheets"] = [s.model_dump(mode="json") for s in sheets.items]
        # What each file is, not its bytes: resumes are exported without their files too.
        files = await contract_files.list_files(pool, kek, who, deal["id"])
        deal["files"] = [f.model_dump(mode="json") for f in files.items]
    return {
        "rtrs": await _all(lambda c: rtr.list_rtrs(pool, kek, who, None, None, None, c, MAX_LIMIT)),
        "vendors": [
            v.model_dump(mode="json") for v in (await vendors.list_vendors(pool, who, None)).items
        ],
        "offers": await _all(lambda c: service.list_offers(pool, kek, who, c, MAX_LIMIT)),
        "contracts": deals,
        "invoices": await _all(
            lambda c: invoices.list_invoices(pool, who, None, None, c, MAX_LIMIT)
        ),
    }
