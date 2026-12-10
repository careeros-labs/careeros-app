"""Owner rule 9 Dec 2026: kept job mail stays until the person deletes it. Only a person who
chose a keep time (90 days or 1 year) loses mail older than that, counted from when CareerOS
stored it, and only their own. The scheduler calls forget_old, so these tests run the same
function through the real database function (mail_forget_by_keep_time) and check the scheduler
calls it, and never the old 90-day name.
Every mail and person is made up."""

import ast
from collections.abc import Iterator
from pathlib import Path

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

import careeros_api
from careeros_api.identity import Principal
from careeros_api.mail import service, sync
from tests.conftest import Person, World
from tests.mail.test_mail_sync import KEK, READONLY, REFRESH, clean

pytestmark = pytest.mark.anyio

SRC = Path(careeros_api.__file__).parent


@pytest.fixture(autouse=True)
def tidy(admin_db: str) -> Iterator[None]:
    clean(admin_db)
    yield
    clean(admin_db)


async def connect(pool: AsyncConnectionPool, who: Person, address: str) -> None:
    await service.save(
        pool, KEK, Principal(who.user_id, who.workspace_id, b""), address, [READONLY], REFRESH
    )


def keep_time(admin_db: str, who: Person, days: int | None) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE mail_accounts SET keep_days = %s WHERE user_id = %s", (days, who.user_id)
        )


def kept_mail(admin_db: str, who: Person, tag: str, stored_days_ago: int) -> str:
    """One kept job mail, stored this long ago (received_at is what Gmail says, never the rule)."""
    provider_id = f"{tag}-{who.user_id.hex[-6:]}"
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO mail_messages (workspace_id, user_id, provider_id, from_address, subject,"
            " received_at, created_at) VALUES (%s, %s, %s, 'jobs@vendor.example', 'Java role',"
            " now() - make_interval(days => %s), now() - make_interval(days => %s))",
            (who.workspace_id, who.user_id, provider_id, stored_days_ago, stored_days_ago),
        )
    return provider_id


def left(admin_db: str, who: Person) -> set[str]:
    with psycopg.connect(admin_db) as conn:
        rows = conn.execute(
            "SELECT provider_id FROM mail_messages WHERE user_id = %s", (who.user_id,)
        ).fetchall()
    return {r[0].rsplit("-", 1)[0] for r in rows}


async def test_the_scheduler_calls_forget_old() -> None:
    """The per-person rule is in the database function; the scheduler must run it."""
    tree = ast.parse((SRC / "worker_main.py").read_text())
    scheduler = next(
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.AsyncFunctionDef) and n.name == "run_scheduler"
    )
    calls = {ast.unparse(n.func) for n in ast.walk(scheduler) if isinstance(n, ast.Call)}
    assert "mail_sync.forget_old" in calls


async def test_the_scheduler_and_sync_never_name_the_old_delete() -> None:
    """mail_forget_old was the 90-day delete for everybody. Even a no-op now, nothing here may
    call it: the new code uses only mail_forget_by_keep_time."""
    for name in ("worker_main.py", "mail/sync.py"):
        assert "mail_forget_old" not in (SRC / name).read_text(), name
    assert "mail_forget_by_keep_time" in (SRC / "mail" / "sync.py").read_text()


async def test_the_old_delete_function_deletes_nothing_even_for_a_chosen_keep_time(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    world: World,
    admin_db: str,
) -> None:
    await connect(app_pool, world.meera, "meera@example.com")
    keep_time(admin_db, world.meera, 90)
    await connect(app_pool, world.ravi, "ravi@example.com")
    for who in (world.meera, world.ravi):
        kept_mail(admin_db, who, "ancient", 400)

    async with queue_pool.connection() as conn:
        cur = await conn.execute("SELECT mail_forget_old()")
        assert await cur.fetchone() == (0,)

    assert left(admin_db, world.meera) == {"ancient"}
    assert left(admin_db, world.ravi) == {"ancient"}


async def test_new_code_on_a_database_without_the_new_function_deletes_nothing(
    app_pool: AsyncConnectionPool,
    world: World,
    admin_db: str,
) -> None:
    """A worker started before the migration: its call fails and no mail goes."""
    await connect(app_pool, world.meera, "meera@example.com")
    keep_time(admin_db, world.meera, 90)
    kept_mail(admin_db, world.meera, "ancient", 400)
    with psycopg.connect(admin_db) as conn:
        conn.execute("DROP FUNCTION mail_forget_by_keep_time()")  # undone by the rollback below
        with pytest.raises(psycopg.errors.UndefinedFunction):
            conn.execute("SELECT mail_forget_by_keep_time()")
        conn.rollback()
    assert left(admin_db, world.meera) == {"ancient"}
    with psycopg.connect(admin_db) as conn:
        assert conn.execute("SELECT mail_forget_by_keep_time()").fetchone() == (1,)  # back again


async def test_the_default_keep_setting_deletes_no_kept_mail_of_any_age(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    world: World,
    admin_db: str,
) -> None:
    await connect(app_pool, world.ravi, "ravi@example.com")
    for tag, age in (("new", 1), ("year", 400), ("old", 2000)):
        kept_mail(admin_db, world.ravi, tag, age)

    assert await sync.forget_old(queue_pool) == 0

    assert left(admin_db, world.ravi) == {"new", "year", "old"}


async def test_only_a_person_who_chose_a_keep_time_loses_older_mail_and_only_their_own(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    world: World,
    admin_db: str,
) -> None:
    await connect(app_pool, world.ravi, "ravi@example.com")
    await connect(app_pool, world.meera, "meera@example.com")
    keep_time(admin_db, world.meera, 90)
    for who in (world.ravi, world.meera):
        for tag, age in (("fresh", 10), ("middle", 89), ("past", 91), ("ancient", 400)):
            kept_mail(admin_db, who, tag, age)

    deleted = await sync.forget_old(queue_pool)

    assert deleted == 2
    assert left(admin_db, world.meera) == {"fresh", "middle"}
    # Ravi never chose a time, so a teammate's choice never reaches his mail.
    assert left(admin_db, world.ravi) == {"fresh", "middle", "past", "ancient"}


async def test_a_one_year_choice_keeps_mail_stored_less_than_a_year_ago(
    app_pool: AsyncConnectionPool,
    queue_pool: AsyncConnectionPool,
    world: World,
    admin_db: str,
) -> None:
    await connect(app_pool, world.meera, "meera@example.com")
    keep_time(admin_db, world.meera, 365)
    for tag, age in (("fresh", 10), ("past", 100), ("ancient", 400)):
        kept_mail(admin_db, world.meera, tag, age)

    assert await sync.forget_old(queue_pool) == 1

    assert left(admin_db, world.meera) == {"fresh", "past"}
