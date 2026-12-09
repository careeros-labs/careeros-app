"""Board answers are untrusted: odd data never crashes a read, never invents a fact, never loops."""

import json
from datetime import UTC, datetime, timedelta
from uuid import uuid7

import httpx2
import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.schemas import RawJob
from careeros_api.platform.worker.queue import Task
from careeros_api.sources import service
from careeros_api.sources.readers import READERS, Reader
from careeros_api.sources.readers.common import link_on
from careeros_api.sources.service import retry_after

pytestmark = pytest.mark.anyio


def lever(**row: object) -> bytes:
    base: dict[str, object] = {
        "id": "x1",
        "text": "Engineer",
        "hostedUrl": "https://jobs.lever.co/a/x1",
    }
    return json.dumps([base | row]).encode()


@pytest.mark.parametrize(
    "link",
    [
        "https://apply.workable.com/j/A\tB",  # tab inside
        "https://apply.workable.com/j/A\nB",  # newline inside
        "https://@apply.workable.com/j/AB",  # an empty user name
        "https://apply.workable.com:443/j/AB",  # the default port, written out
        "https://apply.workable.com:/j/AB",  # an empty port
        "https://apply.workable.com./j/AB",  # a trailing dot
        "https://kestrel.recruitee.com./o/x",
        "https://.recruitee.com/o/x",  # an empty first label
        "https://a.kestrel.recruitee.com/o/x",
    ],
)
def test_a_job_link_written_in_an_odd_way_is_refused(link: str) -> None:
    assert link_on(link, "apply.workable.com", "kestrel.recruitee.com") is None


def test_a_plain_job_link_is_kept() -> None:
    for link in ("https://apply.workable.com/j/AB", "https://Kestrel.recruitee.com/o/x"):
        assert link_on(link, "apply.workable.com", "kestrel.recruitee.com") == link


@pytest.mark.parametrize(
    "row",
    [
        {"categories": "Eng"},
        {"workplaceType": 7, "createdAt": 1e300},
        {"salaryRange": {"min": "NaN", "max": 1e400, "currency": "USD"}},
        {"lists": ["not a block", {"text": 5}]},
    ],
)
def test_odd_types_become_unknown_not_a_crash(row: dict[str, object]) -> None:
    (job,) = READERS["lever"].parse(lever(**row), "fictional")
    facts = to_facts(job)
    assert job.posted_at is None or job.posted_at.year < 2300
    assert facts["pay"] == {"value": "unknown"}


def test_nul_bytes_and_broken_characters_are_removed() -> None:
    body = b'[{"id": "x1", "text": "A\\u0000B \\ud800", "hostedUrl": "https://jobs.lever.co/a/x1"}]'
    (job,) = READERS["lever"].parse(body, "fictional")
    assert job.title == "AB"
    assert "\x00" not in json.dumps(job.raw)


def test_greenhouse_location_as_plain_text_is_ignored_safely() -> None:
    body = json.dumps(
        {
            "jobs": [
                {"id": 1, "title": "T", "absolute_url": "https://x.example/1", "location": "NYC"}
            ]
        }
    ).encode()
    (job,) = READERS["greenhouse"].parse(body, "fictional")
    assert job.locations == ()


def test_h6_a_script_apply_link_is_dropped() -> None:
    (job,) = READERS["lever"].parse(lever(applyUrl="javascript:alert(1)"), "fictional")
    assert job.apply_url is None


def test_jobs_without_an_id_are_skipped() -> None:
    body = json.dumps(
        [
            {"id": "x1", "text": "Kept", "hostedUrl": "https://jobs.lever.co/a/x1"},
            {"text": "No id", "hostedUrl": "https://jobs.lever.co/a/x2"},
            {"id": "x3", "text": "Kept too", "hostedUrl": "https://jobs.lever.co/a/x3"},
        ]
    ).encode()
    assert [job.title for job in READERS["lever"].parse(body, "fictional")] == ["Kept", "Kept too"]


@pytest.mark.parametrize(
    ("commitment", "expected"),
    [
        ("Full-time (International)", "full_time"),
        ("Internship", "internship"),
        ("FullTime", "full_time"),
        ("Contract to hire", "contract_to_hire"),
        ("Contractor", "contract"),
        ("Permanent", "unknown"),
    ],
)
def test_h1_employment_type_uses_whole_words(commitment: str, expected: str) -> None:
    (job,) = READERS["lever"].parse(lever(categories={"commitment": commitment}), "fictional")
    assert to_facts(job)["employment_type"]["value"] == expected


@pytest.mark.parametrize(
    ("place", "expected"),
    [
        ("New York (no remote)", "unknown"),
        ("Non-remote, Austin", "unknown"),
        ("Remote, US", "remote"),
    ],
)
def test_h1_a_negated_remote_is_not_remote(place: str, expected: str) -> None:
    (job,) = READERS["lever"].parse(lever(categories={"location": place}), "fictional")
    assert to_facts(job)["workplace"]["value"] == expected


def test_h1_ashby_remote_flag_gives_a_value_but_no_quote() -> None:
    body = json.dumps(
        {
            "jobs": [
                {
                    "id": "a",
                    "title": "T",
                    "jobUrl": "https://jobs.ashbyhq.com/a/a",
                    "isRemote": True,
                }
            ]
        }
    ).encode()
    (job,) = READERS["ashby"].parse(body, "fictional")
    assert to_facts(job)["workplace"] == {
        "value": "remote",
        "quote": None,
        "source": "source_field",
        "confidence": 1.0,
    }


def test_a_huge_retry_after_is_capped_not_an_overflow() -> None:
    now = datetime(2026, 12, 9, tzinfo=UTC)
    assert retry_after("99999999999999", now) == timedelta(hours=24)


async def new_board(ingest_pool: AsyncConnectionPool, url_tail: str = "") -> object:
    slug = f"acme{uuid7().hex[-12:]}"
    return await service.add_board(
        ingest_pool, f"https://jobs.lever.co/{slug}{url_tail}", f"Acme {slug}", "normal"
    )


def task_for(board_id: object) -> Task:
    return Task(
        1, service.TASK_KIND, f"b:{board_id}", None, None, {"board_id": str(board_id)}, 1, 8, 1
    )


async def resolver(host: str, port: int) -> list[str]:
    return ["93.184.216.34"]


def web(body: bytes, status: int = 200) -> httpx2.AsyncClient:
    def answer(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(status, content=body, headers={"content-type": "application/json"})

    return httpx2.AsyncClient(transport=httpx2.MockTransport(answer))


async def test_the_same_board_under_two_links_is_one_board(
    ingest_pool: AsyncConnectionPool,
) -> None:
    slug = f"acme{uuid7().hex[-12:]}"
    first = await service.add_board(ingest_pool, f"https://jobs.lever.co/{slug}", "Acme", "normal")
    second = await service.add_board(
        ingest_pool, f"https://jobs.lever.co/{slug}/", "Acme", "normal"
    )
    assert first == second


async def test_a_parser_crash_is_a_recorded_bad_read_not_a_retry_loop(
    ingest_pool: AsyncConnectionPool, admin_db: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def explode(body: bytes, slug: str) -> list[RawJob]:
        raise KeyError("surprise")

    board_id = await new_board(ingest_pool)
    monkeypatch.setitem(
        READERS, "lever", Reader("lever", "api.lever.co", READERS["lever"].api_url, explode)
    )
    await service.make_read_board(ingest_pool, web(b"[]"), resolver)(task_for(board_id))
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT fail_count, last_error FROM boards WHERE id = %s", (board_id,)
        ).fetchone()
    assert row == (1, "BadExtractionError")


async def test_pausing_a_board_expires_its_jobs_and_resuming_resets_it(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board_id = await new_board(ingest_pool)
    await service.make_read_board(ingest_pool, web(lever()), resolver)(task_for(board_id))
    broken = service.make_read_board(ingest_pool, web(b"", 500), resolver)
    for _ in range(6):
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("UPDATE boards SET backoff_until = NULL WHERE id = %s", (board_id,))
        await broken(task_for(board_id))
    with psycopg.connect(admin_db) as conn:
        status = conn.execute(
            "SELECT b.status, j.status FROM boards b JOIN jobs j ON j.board_id = b.id"
            " WHERE b.id = %s",
            (board_id,),
        ).fetchone()
        url = conn.execute("SELECT url FROM boards WHERE id = %s", (board_id,)).fetchone()
    assert status == ("paused", "expired")
    assert url is not None
    await service.add_board(ingest_pool, str(url[0]), "Acme", "normal")
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT status, fail_count, backoff_until FROM boards WHERE id = %s", (board_id,)
        ).fetchone()
    assert row == ("active", 0, None)


async def test_co_ing_03_a_job_gone_for_two_reads_expires_end_to_end(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board_id = await new_board(ingest_pool)
    one = json.dumps(
        [
            {"id": "keep", "text": "Kept", "hostedUrl": "https://jobs.lever.co/a/keep"},
            {"id": "gone", "text": "Gone", "hostedUrl": "https://jobs.lever.co/a/gone"},
        ]
    ).encode()
    only_kept = json.dumps(
        [{"id": "keep", "text": "Kept", "hostedUrl": "https://jobs.lever.co/a/keep"}]
    ).encode()
    for body in (one, only_kept, only_kept):
        await service.make_read_board(ingest_pool, web(body), resolver)(task_for(board_id))
    with psycopg.connect(admin_db) as conn:
        rows: dict[str, str] = dict(
            conn.execute(
                "SELECT source_job_id, status FROM jobs WHERE board_id = %s", (board_id,)
            ).fetchall()
        )
    assert rows == {"keep": "active", "gone": "expired"}


async def test_nfr_09_ingest_cannot_change_a_private_job(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    with psycopg.connect(admin_db, autocommit=True) as conn:
        ws = conn.execute(
            "INSERT INTO workspaces (kind, name) VALUES ('personal', 'x') RETURNING id"
        ).fetchone()
        assert ws is not None
        conn.execute(
            "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json, content_hash,"
            " first_seen_at, last_seen_at, owner_workspace_id)"
            " VALUES ('paste', %s, 'https://x.example', 'P', 't', '{}', '\\x00', now(), now(), %s)",
            (uuid7().hex, ws[0]),
        )
    async with ingest_pool.connection() as conn:
        cur = await conn.execute(
            "UPDATE jobs SET title = 'changed' WHERE owner_workspace_id IS NOT NULL"
        )
        assert cur.rowcount == 0


async def test_a_title_with_a_nul_byte_is_cleaned_and_saved(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    board_id = await new_board(ingest_pool)
    job_id = uuid7().hex
    body = json.dumps(
        [{"id": job_id, "text": "A\u0000B", "hostedUrl": f"https://jobs.lever.co/a/{job_id}"}]
    ).encode()
    await service.make_read_board(ingest_pool, web(body), resolver)(task_for(board_id))
    with psycopg.connect(admin_db) as conn:
        saved = conn.execute("SELECT title FROM jobs WHERE board_id = %s", (board_id,)).fetchall()
    assert saved == [("AB",)]


def test_greenhouse_boards_may_send_big_answers() -> None:
    assert READERS["greenhouse"].max_bytes == 80_000_000
    assert READERS["lever"].max_bytes == 5_000_000
