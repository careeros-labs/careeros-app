"""Board packs: the list of boards written out as JSON and read back in, so a list of sources can
be moved between installs or shared. Fictional companies only."""

from uuid import uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.sources import service

pytestmark = pytest.mark.anyio


def mark() -> str:
    return uuid7().hex[-10:]


async def test_c16_a_pack_holds_each_board_with_its_reader_and_tier(
    ingest_pool: AsyncConnectionPool,
) -> None:
    m = mark()
    rows = [
        {"company": f"Example Bank {m}", "url": f"https://jobs.lever.co/bank{m}", "tier": "hot"},
        {
            "company": f"Example Bank {m}",
            "url": f"https://careers.bank{m}.example.com/jobs",
            "reader": "careers_site",
        },
        {
            "company": f"Meera Staffing {m}",
            "url": f"https://jobs.staffing{m}.example.com/feed.xml#latest",
            "reader": "job_feed",
            "tier": "cold",
        },
    ]
    added, skipped = await service.add_boards(ingest_pool, rows, "normal")
    pack = [row for row in await service.export_boards(ingest_pool) if m in row["company"]]
    assert (added, skipped) == (3, [])
    assert pack == [
        {
            "company": f"Example Bank {m}",
            "url": f"https://careers.bank{m}.example.com",
            "reader": "careers_site",
            "tier": "normal",
            "status": "active",
        },
        {
            "company": f"Example Bank {m}",
            "url": f"https://jobs.lever.co/bank{m}",
            "reader": "lever",
            "tier": "hot",
            "status": "active",
        },
        {
            "company": f"Meera Staffing {m}",
            "url": f"https://jobs.staffing{m}.example.com/feed.xml",
            "reader": "job_feed",
            "tier": "cold",
            "status": "active",
        },
    ]


async def test_c16_a_pack_read_back_adds_nothing_new(ingest_pool: AsyncConnectionPool) -> None:
    m = mark()
    rows = [
        {"company": f"Arjun Labs {m}", "url": f"https://boards.greenhouse.io/arjun{m}"},
        {
            "company": f"Arjun Labs {m}",
            "url": f"https://arjun{m}.example.com/jobs.rss",
            "reader": "job_feed",
        },
    ]
    await service.add_boards(ingest_pool, rows, "normal")
    pack = [row for row in await service.export_boards(ingest_pool) if m in row["company"]]
    again, skipped = await service.add_boards(ingest_pool, pack, "cold")
    assert (again, skipped) == (0, [])
    assert [row for row in await service.export_boards(ingest_pool) if m in row["company"]] == pack


async def test_c16_a_paused_board_stays_paused_through_a_pack(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    m = mark()
    url = f"https://jobs.lever.co/priya{m}"
    pack = [{"company": f"Priya Co {m}", "url": url, "status": "paused"}]
    added, skipped = await service.add_boards(ingest_pool, pack, "normal")
    with psycopg.connect(admin_db) as conn:
        stored = conn.execute("SELECT status FROM boards WHERE url = %s", (url,)).fetchone()
    exported = [row for row in await service.export_boards(ingest_pool) if m in row["company"]]
    assert (added, skipped, stored) == (1, [], ("paused",))
    assert exported[0]["status"] == "paused"


async def test_c16_odd_rows_in_a_pack_are_skipped_not_guessed(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    m = mark()
    rows = [
        {"company": f"Lina Co {m}", "url": f"https://jobs.lever.co/lina{m}", "tier": "urgent"},
        {"company": f"Lina Co {m}", "url": f"https://lina{m}.example.com", "reader": "made_up"},
        {"company": f"Lina Co {m}", "url": f"http://lina{m}.example.com", "reader": "careers_site"},
        {
            "company": f"Lina Co {m}",
            "url": f"https://lina{m}.example.com/jobs",
        },  # no reader: not an ATS
        {"company": f"Lina Co {m}", "url": 7},
        {"company": f"Lina Co {m}", "url": f"https://jobs.lever.co/lina{m}b", "status": "gone"},
    ]
    added, skipped = await service.add_boards(ingest_pool, rows, "normal")  # type: ignore[arg-type]
    with psycopg.connect(admin_db) as conn:
        stored = conn.execute(
            "SELECT count(*) FROM boards b JOIN companies c ON c.id = b.company_id"
            " WHERE c.name = %s",
            (f"Lina Co {m}",),
        ).fetchone()
    assert added == 0
    assert skipped == [
        f"https://jobs.lever.co/lina{m}",
        f"https://lina{m}.example.com",
        f"http://lina{m}.example.com",
        f"https://lina{m}.example.com/jobs",
        "7",
        f"https://jobs.lever.co/lina{m}b",
    ]
    assert stored == (0,)


async def test_c16_a_careers_site_in_the_pack_pauses_the_old_workday_board_once(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    """Installs seeded before 10 Dec keep the old Workday board of a company the starter list now
    reads from its careers site (#346): loading the list again pauses it, never deletes it, so the
    company is not read twice. Its jobs are never closed by this (someone may have saved one: it
    must not say "Closed"). Only a row with "replaces": "workday" pauses anything; another
    company's Workday board stays."""
    m = mark()
    workday = f"https://acme{m}.wd5.myworkdayjobs.com/External"
    other = f"https://lina{m}.wd1.myworkdayjobs.com/Careers"
    old = [
        {"company": f"Acme {m}", "url": workday},
        {"company": f"Lina Labs {m}", "url": other},
    ]
    await service.add_boards(ingest_pool, old, "normal")
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json, content_hash,"
            " first_seen_at, last_seen_at, board_id)"
            " SELECT 'workday', %s, %s, 'Analyst', 't', '{}', '\\x00', now(), now(), id"
            " FROM boards WHERE url = %s",
            (f"{m}-1", f"{workday}/job/1", workday),
        )
    site = {
        "company": f"Acme {m}",
        "url": f"https://careers.acme{m}.example.com",
        "reader": "careers_site",
    }
    plain = await service.add_boards(ingest_pool, [site], "normal")  # no "replaces": pauses nothing
    with psycopg.connect(admin_db) as conn:
        untouched = conn.execute("SELECT status FROM boards WHERE url = %s", (workday,)).fetchone()
    assert (plain, untouched) == ((1, []), ("active",))
    new = [site | {"replaces": "workday"}]
    first = await service.add_boards(ingest_pool, new, "normal")
    again = await service.add_boards(ingest_pool, new, "normal")
    with psycopg.connect(admin_db) as conn:
        boards: dict[str, str] = dict(
            conn.execute(
                "SELECT reader, status || ' ' || coalesce(last_error, '') FROM boards b"
                " JOIN companies c ON c.id = b.company_id WHERE c.name LIKE %s",
                (f"Acme {m}",),
            ).fetchall()
        )
        kept = conn.execute("SELECT status FROM boards WHERE url = %s", (other,)).fetchone()
        jobs = conn.execute(
            "SELECT status FROM jobs WHERE source_job_id = %s", (f"{m}-1",)
        ).fetchall()
    assert (first, again) == ((0, []), (0, []))  # the careers site was added above
    assert boards == {
        "workday": "paused Paused: replaced by the careers site (10 Dec)",
        "careers_site": "active ",
    }
    assert (kept, jobs) == (("active",), [("active",)])
