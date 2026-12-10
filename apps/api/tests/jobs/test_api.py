"""Job search and detail: filters, paging, facts with proof, private jobs staying private."""

import random
from uuid import UUID, uuid7

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

Params = dict[str, str | int | list[str]]


def titles(body: dict[str, object]) -> list[str]:
    items = body["items"]
    assert isinstance(items, list)
    return [item["title"].split(" zq")[0] for item in items]


async def test_co_srch_01_search_is_newest_first_with_facts_and_proof(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        body = client.get("/api/v1/jobs/search", params={"q": marker}).json()
    assert titles(body) == ["Data Analyst", "React Engineer", "Java Developer"]
    assert body["approx_total"] == 3
    java = body["items"][2]
    assert java["workplace"] == "hybrid"
    # Listed on the company's own board, so the company itself is hiring.
    assert (java["company"]["kind"], java["company"]["kind_quote"]) == ("employer", None)
    assert java["workplace_quote"] is None  # the board gave only a flag, no words
    assert java["apply_url"] == f"https://jobs.example.com/{marker}/1/apply"
    react = body["items"][1]
    assert (react["workplace"], react["workplace_quote"]) == ("remote", "Remote - United States")
    assert java["employment_type"]["value"] == ["contract"]
    assert java["employment_type"]["quote"] == "Contract"
    assert java["pay"]["min"] == {"amount": "70", "currency": "USD", "period": "hour"}
    assert java["tax_terms"] == {
        "value": ["c2c", "w2"],
        "quote": "C2C or W2.",
        "source": "rules",
        "confidence": 0.9,
    }
    assert body["items"][0]["workplace"] is None
    assert body["items"][0]["closed"] is False
    assert [item["quality_flags"] for item in body["items"]] == [[], [], []]  # no warning signs


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"workplace": "remote"}, ["React Engineer"]),
        ({"workplace": ["remote", "hybrid"]}, ["React Engineer", "Java Developer"]),
        ({"employment_type": "contract"}, ["Java Developer"]),
        ({"location": "dallas"}, ["Java Developer"]),
        ({"posted_within": 3}, ["Data Analyst", "React Engineer"]),
        ({"tax_terms": "c2c"}, ["Java Developer"]),
        ({"tax_terms": "1099"}, []),
    ],
)
async def test_co_srch_02_filters(
    ingest_pool: AsyncConnectionPool, world: World, params: Params, expected: list[str]
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        body = client.get("/api/v1/jobs/search", params={"q": marker, **params}).json()
    assert titles(body) == expected


async def test_co_ing_10_the_type_filter_finds_types_read_from_the_text(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool, analyst_text="SQL. Part-time role, 20 hours a week.")
    with signed_in_client("ravi@example.com") as client:
        body = client.get(
            "/api/v1/jobs/search", params={"q": marker, "employment_type": "part_time"}
        ).json()
    assert titles(body) == ["Data Analyst"]
    assert body["items"][0]["employment_type"]["value"] == ["part_time"]
    assert body["items"][0]["level"]["value"] is None


@pytest.mark.parametrize(
    ("level", "expected"),
    [
        ("senior", ["Senior Java Developer"]),
        (["junior", "senior"], ["Senior Java Developer"]),
        ("mid_level", []),
    ],
)
async def test_co_srch_02_level_filter_skips_jobs_with_no_level(
    ingest_pool: AsyncConnectionPool, world: World, level: str | list[str], expected: list[str]
) -> None:
    marker = await seed(ingest_pool, java_title="Senior Java Developer")
    with signed_in_client("ravi@example.com") as client:
        body = client.get("/api/v1/jobs/search", params={"q": marker, "level": level}).json()
        unknown = client.get("/api/v1/jobs/search", params={"level": "unknown"})
    assert titles(body) == expected
    assert unknown.status_code == 422


async def test_co_srch_01_pages_with_a_cursor(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    seen: list[str] = []
    with signed_in_client("ravi@example.com") as client:
        params: Params = {"q": marker, "limit": 2}
        while True:
            body = client.get("/api/v1/jobs/search", params=params).json()
            seen += titles(body)
            if body["next_cursor"] is None:
                break
            params["cursor"] = body["next_cursor"]
        broken = client.get("/api/v1/jobs/search", params={"cursor": "not-a-cursor"})
    assert seen == ["Data Analyst", "React Engineer", "Java Developer"]
    assert broken.status_code == 422
    assert broken.json()["error"]["code"] == "validation_failed"


async def test_co_srch_02_unknown_filter_values_are_refused(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        response = client.get("/api/v1/jobs/search", params={"posted_within": 5})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


async def test_co_tax_01_job_detail_has_text_source_and_days_open(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        job_id = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][2]["id"]
        detail = client.get(f"/api/v1/jobs/{job_id}").json()
        missing = client.get(f"/api/v1/jobs/{uuid7()}")
    assert detail["description"] == "Spring Boot. C2C or W2."
    assert detail["source"]["url"].endswith("/1")
    assert detail["activity"]["days_open"] == 10
    # The posting says nothing about who may be hired: all four are null; the note is always sent.
    assert detail["work_authorization"] == {
        "citizenship": {"value": None, "quote": None, "source": None, "confidence": None},
        "sponsorship": {"value": None, "quote": None, "source": None, "confidence": None},
        "clearance": {"value": None, "quote": None, "source": None, "confidence": None},
        "export_control": {"value": None, "quote": None, "source": None, "confidence": None},
        "note": "General information from the posting text, not legal advice.",
    }
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "not_found"


async def test_h7_another_workspaces_private_job_is_never_shown(
    world: World, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "INSERT INTO jobs (source, source_job_id, url, title, raw_text, raw_json, content_hash,"
            " first_seen_at, last_seen_at, owner_workspace_id, captured_by)"
            " VALUES ('paste', %s, 'https://x.example', %s, 't', '{}', '\\x00', now(), now(), %s,"
            " %s) RETURNING id",
            (marker, f"Pasted {marker}", world.meera.workspace_id, world.meera.user_id),
        ).fetchone()
    assert row is not None
    private_id: UUID = row[0]
    with signed_in_client("ravi@example.com") as client:
        assert client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"] == []
        assert client.get(f"/api/v1/jobs/{private_id}").status_code == 404
    with signed_in_client("meera@example.com") as client:
        assert titles(client.get("/api/v1/jobs/search", params={"q": marker}).json()) == ["Pasted"]
        assert client.get(f"/api/v1/jobs/{private_id}").status_code == 200


async def test_co_srch_01_percent_and_underscore_are_plain_characters(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        percent = client.get("/api/v1/jobs/search", params={"q": f"{marker}%"}).json()
        underscore = client.get("/api/v1/jobs/search", params={"q": f"{marker[:3]}_{marker[4:]}"})
    assert percent["items"] == []
    assert underscore.json()["items"] == []


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ('"react engineer" {m}', ["React Engineer"]),
        ("{m} java OR typescript", ["React Engineer", "Java Developer"]),
        ("{m} -analyst", ["React Engineer", "Java Developer"]),
        ('{m} -"spring boot"', ["Data Analyst", "React Engineer"]),
        ("title:{m} title:data", ["Data Analyst"]),
        ('company:"example health {m}" title:java', ["Java Developer"]),
        ('{m} -company:"Example Health"', []),
        ("{m} skill:spring skill:c2c", ["Java Developer"]),
        ("{m} skill:spr", []),  # a skill is a whole word
        ("{m} skill:SQL OR skill:typescript", ["Data Analyst", "React Engineer"]),
        ("company:{m}%", []),
        ("skill:{m}.", []),
    ],
)
async def test_co_srch_01_search_language(
    ingest_pool: AsyncConnectionPool, world: World, q: str, expected: list[str]
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        body = client.get("/api/v1/jobs/search", params={"q": q.format(m=marker)}).json()
    assert titles(body) == expected


async def test_co_srch_01_broken_search_text_still_answers(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    odd = ['"', "-", "company:", 'skill:"', "OR", "-OR", "c++ (x|y)* [a", "\\"]
    odd += ["'; DROP TABLE jobs"]
    odd += ['skill:"c++ (x|y)* [a{2,"', "skill:\\", "-skill:***=", "skill:é\u0301"]
    pieces = ['"', "-", "OR", "company:", "skill:", "title:", "a", "+", "\\", "(", "[", "%"]
    rng = random.Random(11)  # noqa: S311 - a fixed seed for repeatable fuzz text, not secrets
    odd += ["".join(rng.choice([*pieces, " "]) for _ in range(12)) for _ in range(20)]
    with signed_in_client("ravi@example.com") as client:
        for q in odd:
            assert client.get("/api/v1/jobs/search", params={"q": q}).status_code == 200, q
        unclosed = client.get("/api/v1/jobs/search", params={"q": f'title:"{marker}'}).json()
    assert titles(unclosed) == ["Data Analyst", "React Engineer", "Java Developer"]
