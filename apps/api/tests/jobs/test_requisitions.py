"""Copies of one job on several boards join one requisition, only on proof. Fictional data only.

Proof: the same requisition id for the same employer, the same link, or the same ATS posting. The
same title and place alone never link: a wrong link would hide a real job behind another one.
"""

import time
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs import repo
from careeros_api.jobs import requisitions as rq
from careeros_api.jobs.schemas import RawJob
from careeros_api.platform.db import scoped_tx
from tests.conftest import World
from tests.support.client import signed_in_client

T0 = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
B1, B2 = uuid7(), uuid7()


def copy(
    board: UUID | None, company: str, url: str = "", text: str = "", apply: str = ""
) -> rq.Copy:
    return rq.Copy(board, rq.proof_keys(company, url, apply or None, text))


# The pure rules, ported from the old app's tests.


def test_co_ing_02_normalizers() -> None:
    assert rq.norm_company("Acme, Inc.") == rq.norm_company("ACME") == "acme"
    assert rq.norm_company("Globex Corporation LLC") == "globex"
    assert rq.norm_title("Python  Developer!") == "python developer"
    assert rq.norm_title("C++ / C# Engineer") == "c++ c# engineer"


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("Req ID 4521", {"4521"}),
        ("Requisition ID: R-12345.", {"R-12345"}),
        ("Req #77", {"77"}),
        ("Job Requisition ID JR-0042", {"JR-0042"}),
        ("req. no. ab_12", {"AB_12"}),
        ("Requirements: 5 years", set()),
        ("Reqs 3+ years", set()),
        ("required 4 days", set()),
        ("Req ID: none given", set()),
    ],
)
def test_co_ing_02_req_id_parser(text: str, want: set[str]) -> None:
    assert rq.req_ids(text) == want


@pytest.mark.parametrize(
    ("url", "want"),
    [
        ("https://www.X.com/jobs/7/?utm_source=a", "x.com/jobs/7"),
        ("https://x.com/jobs/7?b=2&a=1&utm_medium=x", "x.com/jobs/7?a=1&b=2"),
        ("https://acme.example/", ""),
        ("https://acme.example", ""),
        ("not a link", ""),
        ("", ""),
        (None, ""),
    ],
)
def test_co_ing_02_canonical_url(url: str | None, want: str) -> None:
    assert rq.canonical_url(url) == want


def test_co_ing_02_same_req_id_same_employer_is_proof() -> None:
    a = copy(B1, "Acme", text="Python FastAPI. Req ID 4521")
    b = copy(B2, "Acme, Inc.", text="Python. Requisition ID: 4521")
    assert rq.evidence(a, b) == "req acme 4521"


def test_co_ing_02_same_req_id_other_employer_is_not_proof() -> None:
    a = copy(B1, "Acme", text="Req ID 4521")
    assert rq.evidence(a, copy(B2, "Globex", text="Req ID 4521")) is None


def test_co_ing_02_agency_with_the_end_client_and_its_req_id_is_proof() -> None:
    a = copy(B1, "Acme", text="Python FastAPI. Req ID 4521")
    agency = copy(B2, "TalentBridge Staffing", text="Our end client: Acme. Req #4521. W2 only.")
    no_client = copy(B2, "TalentBridge Staffing", text="Req ID 4521. W2 only.")
    assert rq.evidence(a, agency) == "req acme 4521"
    assert rq.evidence(a, no_client) is None


def test_co_ing_02_same_text_with_other_req_ids_or_no_proof_is_not_proof() -> None:
    text = "We build payments. Python FastAPI, AWS. Req ID {}"
    assert (
        rq.evidence(copy(B1, "Acme", text=text.format(1)), copy(B2, "Acme", text=text.format(2)))
        is None
    )
    plain = "A long reused description. Python FastAPI, AWS, payments."
    assert rq.evidence(copy(B1, "Acme", text=plain), copy(B2, "Acme", text=plain)) is None


def test_co_ing_02_same_ats_posting_on_two_hosts_is_proof() -> None:
    a = copy(B1, "Acme", url="https://job-boards.greenhouse.io/acme/jobs/1")
    b = copy(B2, "Acme Feed", url="https://boards.greenhouse.io/acme/jobs/1?utm_source=feed")
    assert rq.evidence(a, b) == "post greenhouse:acme:1"
    lever = "https://jobs.lever.co/acme/0b3c2f4e-1111-4222-8333-944455556666"
    assert rq.evidence(copy(B1, "A", url=lever), copy(B2, "B", apply=lever + "/apply")) == (
        "post lever:acme:0b3c2f4e-1111-4222-8333-944455556666"
    )
    other = copy(B2, "Acme", url="https://boards.greenhouse.io/acme/jobs/2")
    assert rq.evidence(a, other) is None


def test_co_ing_02_same_link_for_the_same_employer_is_proof_a_bare_site_is_not() -> None:
    a = copy(B1, "Acme", url="https://careers.acme.example/jobs/77/")
    b = copy(B2, "Acme", url="https://www.careers.acme.example/jobs/77?utm_medium=x")
    assert rq.evidence(a, b) == "url acme careers.acme.example/jobs/77"
    assert rq.evidence(a, copy(B2, "Globex", url="https://careers.acme.example/jobs/77")) is None
    bare = (
        copy(B1, "Acme", url="https://acme.example/"),
        copy(B2, "Acme", url="https://acme.example"),
    )
    assert rq.evidence(*bare) is None


def test_co_ing_02_a_posting_with_several_req_ids_proves_nothing_by_them() -> None:
    # It could be any of them; using each would chain two real openings into one.
    many = copy(B1, "Acme", text="Req ID 7. Also hiring for Req ID 9.")
    assert rq.evidence(many, copy(B2, "Acme", text="Req ID 7")) is None
    assert rq.evidence(many, copy(B2, "Acme", text="Req ID 9")) is None


def test_co_ing_02_same_board_is_never_one_opening() -> None:
    a = copy(B1, "Acme", text="Req ID 4521")
    assert rq.evidence(a, copy(B1, "Acme", text="Req ID 4521")) is None


def test_co_ing_02_pick_needs_exactly_one_requisition_and_no_copy_on_my_board() -> None:
    me = copy(B1, "Acme", text="Req ID 9")
    r1, r2 = uuid7(), uuid7()
    assert rq.pick(me, [(r1, copy(B2, "Acme", text="Req ID 9"))]) == r1
    two = [(r1, copy(B2, "Acme", text="Req ID 9")), (r2, copy(None, "Acme", text="Req ID 9"))]
    assert rq.pick(me, two) is None  # two candidates: never guess
    blocked = [(r1, copy(B2, "Acme", text="Req ID 9")), (r1, copy(B1, "Acme", text="other"))]
    assert rq.pick(me, blocked) is None  # r1 already holds another posting from my board
    assert rq.pick(me, []) is None


def test_co_ing_02_hostile_text_is_read_fast() -> None:
    hostile = [
        "Req ID:" + " " * 200_000 + "x",
        "req " * 50_000,
        "Requisition #" + "-" * 200_000,
        "end client: " + " " * 200_000 + "x",
        "end client is " * 15_000 + "Req ID 1",
    ]
    # CPU time, not wall time: a busy machine must not fail this; slow backtracking still does.
    started = time.process_time()
    for text in hostile:
        rq.proof_keys("Acme", "https://acme.example/" + "a/" * 1000, None, text)
    assert time.process_time() - started < 1.0


# Ingest: what the board reader stores.


async def new_board(pool: AsyncConnectionPool, company: str) -> tuple[UUID, UUID, str]:
    source = f"test-{uuid7().hex}"
    async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
        company_id = await repo.ensure_company(conn, company)
        cur = await conn.execute(
            "INSERT INTO boards (company_id, reader, url, host) VALUES (%s, 'greenhouse', %s, 'x')"
            " RETURNING id",
            (company_id, f"https://boards.greenhouse.io/{source}"),
        )
        row = await cur.fetchone()
    assert row is not None
    return row[0], company_id, source


def posting(job_id: str, text: str, title: str = "Python Developer", url: str = "") -> RawJob:
    return RawJob(
        source_job_id=job_id,
        title=title,
        url=url or f"https://jobs.example.com/{uuid7().hex}",
        text=text,
        locations=("Remote - US",),
    )


async def save(
    pool: AsyncConnectionPool, board: tuple[UUID, UUID, str], jobs: list[RawJob], at: datetime
) -> None:
    async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
        await repo.upsert_postings(conn, board, jobs, at)


async def expire(
    pool: AsyncConnectionPool, board: tuple[UUID, UUID, str], before: datetime
) -> None:
    async with scoped_tx(pool, user_id=None, workspace_id=None) as conn:
        await repo.expire_missing(conn, board[0], before)


def group(admin_db: str, board: tuple[UUID, UUID, str], job_id: str) -> tuple[UUID, UUID | None]:
    """(job id, requisition id) of a stored public job."""
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT id, requisition_id FROM jobs WHERE source = %s AND source_job_id = %s",
            (board[2], job_id),
        ).fetchone()
    assert row is not None
    return row[0], row[1]


def requisition(admin_db: str, req_id: UUID | None) -> tuple[datetime, int]:
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT first_seen_at, repost_count FROM requisitions WHERE id = %s", (req_id,)
        ).fetchone()
    assert row is not None
    return row[0], row[1]


def marker() -> str:
    return f"zq{uuid7().hex[-10:]}"


@pytest.mark.anyio
async def test_co_ing_02_same_req_id_on_two_boards_is_one_requisition_with_two_copies(
    ingest_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    m = marker()
    acme = await new_board(ingest_pool, f"Acme {m}")
    again = await new_board(ingest_pool, f"Acme {m}, Inc.")
    await save(ingest_pool, acme, [posting("1", "Python FastAPI. Req ID 4521")], T0)
    await save(
        ingest_pool, again, [posting("u1", "Python. Requisition ID: 4521")], T0 + timedelta(hours=2)
    )
    first, second = group(admin_db, acme, "1"), group(admin_db, again, "u1")
    assert first[1] is not None
    assert first[1] == second[1]
    assert requisition(admin_db, first[1]) == (T0, 0)
    with signed_in_client("ravi@example.com") as client:
        card = client.get(f"/api/v1/jobs/{second[0]}").json()
        found = client.get("/api/v1/jobs/search", params={"q": "Python", "limit": 100}).json()
    shown = card["requisition"]
    assert (shown["id"], shown["copies"], shown["repost_count"]) == (str(first[1]), 2, 0)
    assert datetime.fromisoformat(shown["first_seen_at"]) == T0
    # Search still shows both postings; each card says it has 2 copies.
    mine = [i for i in found["items"] if i["id"] in (str(first[0]), str(second[0]))]
    assert [i["requisition"]["copies"] for i in mine] == [2, 2]


@pytest.mark.anyio
async def test_co_ing_02_same_link_on_two_boards_is_one_requisition(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    m = marker()
    a = await new_board(ingest_pool, f"Acme {m}")
    b = await new_board(ingest_pool, f"Acme {m}")
    link = f"https://careers.acme.example/{m}/jobs/77"
    await save(ingest_pool, a, [posting("1", "Python.", url=link + "/")], T0)
    await save(ingest_pool, b, [posting("2", "Other words.", url=link + "?utm_source=x")], T0)
    assert group(admin_db, a, "1")[1] == group(admin_db, b, "2")[1]


@pytest.mark.anyio
async def test_co_ing_02_same_title_and_place_alone_stay_two_requisitions(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    m = marker()
    acme = await new_board(ingest_pool, f"Acme {m}")
    globex = await new_board(ingest_pool, f"Globex {m}")
    acme2 = await new_board(ingest_pool, f"Acme {m}")
    text = "A long reused description. Python FastAPI, AWS, payments."
    await save(ingest_pool, acme, [posting("1", text + " Req ID 4521")], T0)
    await save(ingest_pool, globex, [posting("2", text + " Req ID 4521")], T0)
    await save(ingest_pool, acme2, [posting("3", text + " Req ID 4522")], T0)
    reqs = {group(admin_db, board, i)[1] for board, i in ((acme, "1"), (globex, "2"), (acme2, "3"))}
    assert len(reqs) == 3
    assert None not in reqs


@pytest.mark.anyio
async def test_co_ing_02_same_board_two_postings_never_join(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    m = marker()
    acme = await new_board(ingest_pool, f"Acme {m}")
    other = await new_board(ingest_pool, f"Acme {m}")
    await save(ingest_pool, acme, [posting("1", "Req ID 7"), posting("2", "Req ID 7")], T0)
    await save(ingest_pool, other, [posting("3", "Req ID 7")], T0)  # two candidates: never guess
    reqs = {group(admin_db, board, i)[1] for board, i in ((acme, "1"), (acme, "2"), (other, "3"))}
    assert len(reqs) == 3


@pytest.mark.anyio
async def test_co_ing_02_a_changed_posting_without_its_proof_leaves_the_group(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    m = marker()
    a = await new_board(ingest_pool, f"Acme {m}")
    b = await new_board(ingest_pool, f"Acme {m}")
    await save(ingest_pool, a, [posting("1", "Req ID 5")], T0)
    await save(ingest_pool, b, [posting("2", "Req ID 5")], T0)
    together = group(admin_db, b, "2")[1]
    assert group(admin_db, a, "1")[1] == together
    await save(ingest_pool, a, [posting("1", "Req ID 6")], T0 + timedelta(hours=1))
    assert group(admin_db, a, "1")[1] != together
    assert group(admin_db, b, "2")[1] == together
    await save(ingest_pool, b, [posting("2", "Req ID 5"), posting("3", "Req ID 6")], T0)
    assert group(admin_db, b, "3")[1] == group(admin_db, a, "1")[1]


@pytest.mark.anyio
async def test_co_ing_02_jobs_saved_before_requisitions_are_linked_on_the_next_read(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    m = marker()
    a = await new_board(ingest_pool, f"Acme {m}")
    b = await new_board(ingest_pool, f"Acme {m}")
    await save(ingest_pool, a, [posting("1", "Req ID 31")], T0)
    await save(ingest_pool, b, [posting("2", "Req ID 31")], T0)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE jobs SET requisition_id = NULL, proof_keys = NULL WHERE source IN (%s, %s)",
            (a[2], b[2]),
        )
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        await repo.mark_seen(conn, a[2], ["1"], T0 + timedelta(hours=1))
    await save(ingest_pool, b, [posting("2", "Req ID 31")], T0 + timedelta(hours=1))
    first = group(admin_db, a, "1")[1]
    assert first is not None
    assert first == group(admin_db, b, "2")[1]


@pytest.mark.anyio
async def test_co_ing_02_repost_after_expiry_keeps_the_first_seen_date_and_counts(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    m = marker()
    a = await new_board(ingest_pool, f"Acme {m}")
    b = await new_board(ingest_pool, f"Acme {m}")
    days = [T0 + timedelta(days=n) for n in range(6)]
    await save(ingest_pool, a, [posting("1", "Req ID 88")], days[0])
    req_id = group(admin_db, a, "1")[1]
    await expire(ingest_pool, a, days[1])
    await save(ingest_pool, a, [posting("1", "Req ID 88")], days[2])  # the same posting is back
    assert group(admin_db, a, "1")[1] == req_id
    assert requisition(admin_db, req_id) == (T0, 1)
    await save(ingest_pool, b, [posting("2", "Req ID 88")], days[3])  # a copy while one is open
    assert requisition(admin_db, req_id) == (T0, 1)
    await expire(ingest_pool, a, days[4])
    await expire(ingest_pool, b, days[4])
    # A new posting on another board while every copy is closed. (On board a or b it would stay
    # apart: one board's two postings are two openings.)
    c = await new_board(ingest_pool, f"Acme {m}")
    await save(ingest_pool, c, [posting("3", "Req ID 88. Posted again.")], days[5])
    assert group(admin_db, c, "3")[1] == req_id
    assert requisition(admin_db, req_id) == (T0, 2)


@pytest.mark.anyio
async def test_h7_a_private_captured_job_never_joins_a_public_requisition(
    ingest_pool: AsyncConnectionPool, admin_db: str, world: World
) -> None:
    m = marker()
    link = f"https://careers.example.com/{m}"
    capture = {
        "url": link,
        "posting": {
            "title": "Python Developer",
            "company": f"Acme {m}",
            "description": "Req ID 4521",
        },
    }
    with signed_in_client("ravi@example.com") as client:
        private_id = client.post("/api/v1/jobs/capture", json=capture).json()["id"]
    a = await new_board(ingest_pool, f"Acme {m}")
    await save(ingest_pool, a, [posting("1", "Req ID 4521", url=link)], T0)
    public_id, req_id = group(admin_db, a, "1")
    with psycopg.connect(admin_db) as conn:
        row = conn.execute(
            "SELECT requisition_id FROM jobs WHERE id = %s", (private_id,)
        ).fetchone()
    assert row == (None,)
    with signed_in_client("ravi@example.com") as client:
        assert client.get(f"/api/v1/jobs/{private_id}").json()["requisition"] is None
        assert client.get(f"/api/v1/jobs/{public_id}").json()["requisition"]["copies"] == 1
    with signed_in_client("meera@example.com") as client:
        assert client.get(f"/api/v1/jobs/{private_id}").status_code == 404
        assert client.get(f"/api/v1/jobs/{public_id}").json()["requisition"]["copies"] == 1
    # Even the table owner cannot put a private job into a requisition.
    with psycopg.connect(admin_db) as conn, pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("UPDATE jobs SET requisition_id = %s WHERE id = %s", (req_id, private_id))
