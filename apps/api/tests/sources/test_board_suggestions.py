"""Suggested boards: job links to ATS boards we do not read yet. Admins only; fictional data."""

from collections.abc import Iterator
from uuid import UUID, uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.main import create_app
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client

pytestmark = pytest.mark.anyio

SUGGESTIONS = "/api/v1/admin/sources/suggestions"
DISMISS = f"{SUGGESTIONS}/dismiss"
LINA = "lina@example.com"
PRIVATE_TITLE = "Private role Meera saved"


@pytest.fixture
def lina(admin_db: str, world: World) -> Iterator[TestClient]:
    with signed_in_client(LINA) as client:
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("UPDATE users SET role = 'admin' WHERE email = %s", (LINA,))
        yield client


def job(
    admin_db: str,
    url: str,
    apply_url: str | None = None,
    owner: UUID | None = None,
    title: str = "Analyst",
) -> None:
    """A public job (owner None) or a job someone captured into their workspace."""
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "INSERT INTO jobs (source, source_job_id, url, apply_url, title, raw_text, raw_json,"
            " content_hash, first_seen_at, last_seen_at, owner_workspace_id)"
            " VALUES (%s, %s, %s, %s, %s, '', '{}', '\\x00', now(), now(), %s)",
            ("capture" if owner else "test", uuid7().hex, url, apply_url, title, owner),
        )


def mine(client: TestClient, marker: str) -> list[dict[str, object]]:
    response = client.get(SUGGESTIONS)
    assert response.status_code == 200, response.text
    return [s for s in response.json() if marker in str(s["url"])]


def test_co_src_04_links_to_boards_we_do_not_read_are_suggested(
    lina: TestClient, admin_db: str, world: World
) -> None:
    m = uuid7().hex[-8:]
    # A public job whose apply link goes to another company's Lever board, twice.
    job(
        admin_db,
        f"https://example.com/{m}/1",
        f"https://jobs.lever.co/lev{m}/1",
        title="Data Analyst",
    )
    job(admin_db, f"https://example.com/{m}/2", f"https://jobs.lever.co/lev{m}/2/apply")
    # A board that only Meera's capture points at: never suggested, it would name her search.
    job(
        admin_db,
        f"https://wd{m}.wd5.myworkdayjobs.com/en-US/External/job/Austin/Role_R1",
        owner=world.meera.workspace_id,
        title=PRIVATE_TITLE,
    )
    # A board public jobs already show: one capture there is too few to count (fewer than 3).
    job(admin_db, f"https://example.com/{m}/3", f"https://jobs.ashbyhq.com/ash{m}/3", title="SRE")
    job(
        admin_db,
        f"https://jobs.ashbyhq.com/ash{m}/4",
        owner=world.meera.workspace_id,
        title=PRIVATE_TITLE,
    )
    # Not boards: a Greenhouse embed page, a plain web site.
    job(admin_db, f"https://boards.greenhouse.io/embed/job_app?for=x{m}")
    job(admin_db, f"https://careers.example.com/{m}")

    lever = mine(lina, f"lev{m}")
    assert lever == [
        {
            "url": f"https://jobs.lever.co/lev{m}",
            "reader": "lever",
            "company_guess": f"Lev{m}",
            "jobs": 2,
            "public_jobs": 2,
            "example_title": "Data Analyst",
            "example_url": f"https://jobs.lever.co/lev{m}/1",
        }
    ]
    assert mine(lina, f"wd{m}") == []
    ashby = mine(lina, f"ash{m}")
    assert len(ashby) == 1
    assert (ashby[0]["jobs"], ashby[0]["public_jobs"]) == (1, 1)  # the 1 save stays hidden
    assert ashby[0]["example_title"] == "SRE"
    assert ashby[0]["example_url"] == f"https://jobs.ashbyhq.com/ash{m}/3"
    response = lina.get(SUGGESTIONS)
    assert PRIVATE_TITLE not in response.text
    assert "embed" not in {str(s["url"]).rsplit("/", 1)[-1] for s in response.json()}


def test_co_src_04_a_board_we_read_or_dismissed_is_not_suggested(
    lina: TestClient, admin_db: str
) -> None:
    m = uuid7().hex[-8:]
    job(admin_db, f"https://example.com/{m}/1", f"https://jobs.ashbyhq.com/ash{m}/1")
    job(admin_db, f"https://example.com/{m}/2", f"https://boards.greenhouse.io/gh{m}/jobs/2")
    assert len(mine(lina, m)) == 2

    added = lina.post(
        "/api/v1/admin/sources", json={"url": f"https://jobs.ashbyhq.com/ash{m}", "company": "Ash"}
    )
    assert added.status_code == 201
    dismissed = lina.post(DISMISS, json={"url": f"https://boards.greenhouse.io/gh{m}/"})
    assert dismissed.status_code == 204, dismissed.text
    assert (
        lina.post(DISMISS, json={"url": f"https://boards.greenhouse.io/gh{m}"}).status_code == 204
    )
    assert mine(lina, m) == []


def test_co_src_04_dismissing_a_link_we_cannot_read_is_refused(lina: TestClient) -> None:
    response = lina.post(DISMISS, json={"url": "https://example.com/jobs"})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


@pytest.mark.parametrize(("method", "path"), [("get", SUGGESTIONS), ("post", DISMISS)])
def test_co_adm_04_suggestions_are_admin_only(world: World, method: str, path: str) -> None:
    kwargs = {} if method == "get" else {"json": {"url": "https://jobs.lever.co/acme"}}
    with signed_in_client("ravi@example.com") as client:
        assert getattr(client, method)(path, **kwargs).status_code == 404
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as anon:
        assert getattr(anon, method)(path, **kwargs).status_code in (401, 403)


async def test_co_adm_04_the_database_refuses_suggestions_to_a_non_admin(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    ravi = world.ravi
    for sql in (
        "SELECT * FROM admin_board_links('lever', 10)",
        "SELECT admin_dismiss_board('x')",
        "SELECT * FROM admin_dismissed_boards()",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            async with scoped_tx(
                app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id
            ) as c:
                await c.execute(sql)


async def test_co_adm_04_the_app_cannot_read_dismissals_directly(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    ravi = world.ravi
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        async with scoped_tx(app_pool, user_id=ravi.user_id, workspace_id=ravi.workspace_id) as c:
            await c.execute("SELECT url FROM board_suggestion_dismissals")


def people_saved(admin_db: str, board: str, people: int) -> None:
    """`people` people, each in their own workspace, each captured one job on `board`."""
    with psycopg.connect(admin_db, autocommit=True) as conn:
        for n in range(people):
            space = conn.execute(
                "INSERT INTO workspaces (kind, name) VALUES ('personal', 'Sam') RETURNING id"
            ).fetchone()
            user = conn.execute(
                "INSERT INTO users (email, name) VALUES (%s, 'Sam') RETURNING id",
                (f"sam.{uuid7().hex}@example.com",),
            ).fetchone()
            assert space is not None
            assert user is not None
            conn.execute(
                "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json,"
                " content_hash, first_seen_at, last_seen_at, owner_workspace_id, captured_by)"
                " VALUES ('capture', %s, %s, %s, '', '{}', '\\x00', now(), now(), %s, %s)",
                (uuid7().hex, f"{board}/{n}", PRIVATE_TITLE, space[0], user[0]),
            )


def test_co_priv_05_saves_of_nine_people_are_never_counted(lina: TestClient, admin_db: str) -> None:
    m = uuid7().hex[-8:]
    job(admin_db, f"https://example.com/{m}/0", f"https://jobs.lever.co/nine{m}/0")
    people_saved(admin_db, f"https://jobs.lever.co/nine{m}", 9)
    found = mine(lina, f"nine{m}")
    assert (found[0]["jobs"], found[0]["public_jobs"]) == (1, 1)


def test_co_priv_05_saves_of_ten_people_count_with_a_little_noise(
    lina: TestClient, admin_db: str
) -> None:
    m = uuid7().hex[-8:]
    job(admin_db, f"https://example.com/{m}/0", f"https://jobs.lever.co/ten{m}/0")
    people_saved(admin_db, f"https://jobs.lever.co/ten{m}", 10)
    found = mine(lina, f"ten{m}")
    # 1 public job + 10 saves, give or take SHARED_NOISE (2)
    assert found[0]["public_jobs"] == 1
    assert 1 + 10 - 2 <= int(str(found[0]["jobs"])) <= 1 + 10 + 2
    assert PRIVATE_TITLE not in str(found)


def test_co_priv_05_noise_moves_only_the_shared_part() -> None:
    from careeros_api.sources.repo import BoardLinks
    from careeros_api.sources.service import SHARED_NOISE, shared_noise, suggestion_from

    def links(jobs: int) -> BoardLinks:
        return BoardLinks("https://jobs.lever.co/acme", jobs, 3, None, None)

    shared = suggestion_from(links(13), noise=-2)
    public_only = suggestion_from(links(3), noise=-2)
    assert shared is not None
    assert public_only is not None
    assert (shared.jobs, public_only.jobs) == (11, 3)
    draws = {shared_noise(b"key", f"https://jobs.lever.co/b{n}", 13) for n in range(500)}
    assert draws <= set(range(-SHARED_NOISE, SHARED_NOISE + 1))
    assert len(draws) > 1


def test_co_priv_05_reading_again_gives_the_same_noise() -> None:
    """Noise drawn fresh on every read would average out to the true count after many reads."""
    from careeros_api.sources.service import shared_noise

    board = "https://jobs.lever.co/acme"
    assert len({shared_noise(b"key", board, 13) for _ in range(50)}) == 1


def test_co_priv_05_the_viewers_own_save_does_not_make_ten(lina: TestClient, admin_db: str) -> None:
    """Lina knows her own save; with 9 other people she could work out the rest."""
    m = uuid7().hex[-8:]
    board = f"https://jobs.lever.co/own{m}"
    job(admin_db, f"https://example.com/{m}/0", f"{board}/0")
    people_saved(admin_db, board, 9)
    with psycopg.connect(admin_db, autocommit=True) as conn:
        me = conn.execute(
            "SELECT u.id, m.workspace_id FROM users u JOIN memberships m ON m.user_id = u.id"
            " WHERE u.email = %s LIMIT 1",
            (LINA,),
        ).fetchone()
        assert me is not None
        conn.execute(
            "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json,"
            " content_hash, first_seen_at, last_seen_at, owner_workspace_id, captured_by)"
            " VALUES ('capture', %s, %s, %s, '', '{}', '\\x00', now(), now(), %s, %s)",
            (uuid7().hex, f"{board}/lina", PRIVATE_TITLE, me[1], me[0]),
        )
    found = mine(lina, f"own{m}")
    assert (found[0]["jobs"], found[0]["public_jobs"]) == (1, 1)
