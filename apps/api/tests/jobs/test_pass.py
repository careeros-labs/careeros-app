"""Pass ("Not for me"): a person hides a job from their own search and Today, and can undo it."""

from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.main import create_app
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.today.test_today import EXCELLENT, post_jobs, wants_zebra_jobs

pytestmark = pytest.mark.anyio

SEARCH = "/api/v1/jobs/search"
PASSED = "/api/v1/jobs/passed"


def fresh_email() -> str:
    return f"pass-{uuid7().hex[-10:]}@example.com"


def ids_by_title(client: TestClient, marker: str, **params: str) -> dict[str, str]:
    items = client.get(SEARCH, params={"q": marker, **params}).json()["items"]
    return {item["title"].split(" zq")[0]: item["id"] for item in items}


async def test_co_srch_pass_hides_the_job_from_search_until_undone(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        java = ids_by_title(client, marker)["Java Developer"]
        passed = client.post(f"/api/v1/jobs/{java}/pass", json={"reason": "no_c2c"})
        hidden = ids_by_title(client, marker)
        total = client.get(SEARCH, params={"q": marker}).json()["approx_total"]
        everything = client.get(SEARCH, params={"q": marker, "include_passed": "true"}).json()
        detail = client.get(f"/api/v1/jobs/{java}").json()
        undone = client.delete(f"/api/v1/jobs/{java}/pass")
        undone_again = client.delete(f"/api/v1/jobs/{java}/pass")
        back = ids_by_title(client, marker)
    assert passed.status_code == 204
    assert list(hidden) == ["Data Analyst", "React Engineer"]
    assert total == 2
    shown = {item["id"]: item["passed"] for item in everything["items"]}
    assert shown[java] is not None
    assert shown[java]["reason"] == "no_c2c"
    assert [p for job_id, p in shown.items() if job_id != java] == [None, None]
    assert detail["passed"]["reason"] == "no_c2c"  # the job itself is still there
    assert (undone.status_code, undone_again.status_code) == (204, 204)
    assert list(back) == ["Data Analyst", "React Engineer", "Java Developer"]


async def test_co_srch_pass_again_changes_the_reason(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        react = ids_by_title(client, marker)["React Engineer"]
        first = client.post(f"/api/v1/jobs/{react}/pass", json={})
        second = client.post(
            f"/api/v1/jobs/{react}/pass", json={"reason": "too_junior", "note": "Wants 2 years"}
        )
        listed = client.get(PASSED).json()
    assert (first.status_code, second.status_code) == (204, 204)
    assert [item["id"] for item in listed["items"]] == [react]
    assert listed["items"][0]["passed"]["reason"] == "too_junior"
    assert listed["items"][0]["passed"]["note"] == "Wants 2 years"
    assert listed["next_cursor"] is None


async def test_co_srch_pass_refuses_unknown_reasons_and_long_notes(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        job = ids_by_title(client, marker)["Data Analyst"]
        odd = client.post(f"/api/v1/jobs/{job}/pass", json={"reason": "hate_it"})
        long = client.post(f"/api/v1/jobs/{job}/pass", json={"note": "x" * 201})
        missing = client.post(f"/api/v1/jobs/{uuid7()}/pass", json={})
    assert (odd.status_code, long.status_code) == (422, 422)
    assert odd.json()["error"]["code"] == "validation_failed"
    assert missing.status_code == 404


async def test_co_srch_passed_jobs_list_newest_first_in_pages(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        ids = ids_by_title(client, marker)
        order = ["Java Developer", "Data Analyst", "React Engineer"]
        for title in order:
            assert client.post(f"/api/v1/jobs/{ids[title]}/pass", json={}).status_code == 204
        seen: list[str] = []
        cursor: str | None = None
        while True:
            page = client.get(PASSED, params={"limit": 2, "cursor": cursor}).json()
            seen += [item["id"] for item in page["items"]]
            cursor = page["next_cursor"]
            if cursor is None:
                break
    assert seen == [ids[t] for t in reversed(order)]


async def test_h7_one_person_never_sees_or_undoes_anothers_pass(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as ravi:
        java = ids_by_title(ravi, marker)["Java Developer"]
        passed = ravi.post(f"/api/v1/jobs/{java}/pass", json={"reason": "bad_company"})
        assert passed.status_code == 204
    with signed_in_client("meera@example.com") as meera:
        meeras = ids_by_title(meera, marker)
        listed = meera.get(PASSED).json()["items"]
        meera.delete(f"/api/v1/jobs/{java}/pass")
    with signed_in_client("ravi@example.com") as ravi:
        still = ravi.get(f"/api/v1/jobs/{java}").json()["passed"]
        ravi.delete(f"/api/v1/jobs/{java}/pass")
    assert "Java Developer" in meeras
    assert java not in [item["id"] for item in listed]
    assert still["reason"] == "bad_company"


async def test_h7_cannot_pass_another_workspaces_private_job(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        captured = ravi.post(
            "/api/v1/jobs/capture",
            json={
                "url": f"https://careers.example.com/{uuid7().hex}",
                "posting": {"title": "Ravi's own find"},
            },
        ).json()
    with signed_in_client("meera@example.com") as meera:
        passed = meera.post(f"/api/v1/jobs/{captured['id']}/pass", json={})
        undo = meera.delete(f"/api/v1/jobs/{captured['id']}/pass")
    assert (passed.status_code, undo.status_code) == (404, 404)


async def test_co_srch_04_today_hides_passed_matches(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {"keep": (EXCELLENT, 1), "pass": (EXCELLENT, 2)})
    with signed_in_client(fresh_email()) as client:
        wants_zebra_jobs(client, marker)
        before = client.get("/api/v1/today").json()["new_matches"]
        passing = next(item["id"] for item in before if item["title"].endswith(" pass"))
        assert client.post(f"/api/v1/jobs/{passing}/pass", json={}).status_code == 204
        after = client.get("/api/v1/today").json()
    assert [item["title"].split()[-1] for item in after["new_matches"]] == ["keep"]
    assert after["counts"]["new_matches"] == 1


def test_g40_pass_needs_sign_in_and_the_csrf_token(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    job = uuid7()
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        answers = [
            client.post(f"/api/v1/jobs/{job}/pass", json={}),
            client.delete(f"/api/v1/jobs/{job}/pass"),
            client.get(PASSED),
        ]
    assert [a.json()["error"]["code"] for a in answers] == ["unauthenticated"] * 3
    with signed_in_client("ravi@example.com") as client:
        del client.headers["X-CSRF-Token"]
        refused = client.post(f"/api/v1/jobs/{job}/pass", json={})
    assert refused.json()["error"]["code"] == "csrf_failed"
