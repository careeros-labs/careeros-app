"""The contract starter pack: saved searches made once from the person's own titles and places when
they finish the welcome. Contract work comes first (owner, 10 Dec 2026). They are ordinary saved
searches, so the person can rename, change or delete them."""

from psycopg_pool import AsyncConnectionPool

from careeros_api.identity import Principal
from careeros_api.jobs.saved import repo
from careeros_api.jobs.saved.schemas import SavedSearchIn, SearchFilters
from careeros_api.jobs.schemas import EmploymentType
from careeros_api.platform.crypto import Kek
from careeros_api.platform.db import scoped_tx
from careeros_api.profile import service as profile
from careeros_api.profile.schemas import Preferences

MAX_SEARCHES = 6
NAME_MAX = 100  # SavedSearchIn.name's limit
CONTRACT: list[EmploymentType] = ["contract", "contract_to_hire"]


def _cut(text: str, room: int) -> str:
    """At most `room` characters, cut at a word edge when there is one."""
    if len(text) <= room:
        return text
    cut = text[:room]
    return (cut.rsplit(" ", 1)[0] if " " in cut else cut).rstrip(" ,;/-")


def _name(title: str, ending: str) -> str:
    """The title is cut first, so the ending (and so two different names) always stays."""
    return _cut(title, NAME_MAX - len(ending)) + ending


def starter_searches(prefs: Preferences) -> list[SavedSearchIn]:
    """Per title: a remote contract search, and one near the first place when there is one."""
    found: list[SavedSearchIn] = []
    for title in prefs.titles:
        found.append(
            SavedSearchIn(
                name=_name(title, ", remote contract"),
                filters=SearchFilters(q=title, employment_type=CONTRACT, workplace=["remote"]),
            )
        )
        if prefs.places:
            place = prefs.places[0]
            found.append(
                SavedSearchIn(
                    name=_name(title, f", contract near {_cut(place, 40)}"),
                    filters=SearchFilters(q=title, employment_type=CONTRACT, location=place),
                )
            )
    return found[:MAX_SEARCHES]


async def save_starter_pack(pool: AsyncConnectionPool, kek: Kek, who: Principal) -> None:
    """Does nothing when the person already has any saved search (theirs are never mixed up)."""
    async with scoped_tx(pool, user_id=who.user_id, workspace_id=who.workspace_id) as conn:
        # Two welcome PATCHes at once wait for each other here; the second finds the pack.
        await conn.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"starter:{who.user_id}",)
        )
        if await repo.list_all(conn, who.workspace_id):
            return
        prefs = await profile.own_preferences(conn, kek, who)
        for wanted in starter_searches(prefs) if prefs else []:
            await repo.insert(
                conn,
                wanted.model_dump(mode="json")
                | {"workspace_id": who.workspace_id, "user_id": who.user_id},
            )
