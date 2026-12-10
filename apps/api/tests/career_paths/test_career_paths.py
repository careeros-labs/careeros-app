"""L5 career-path adviser (rules only): which path your confirmed stories and your open tracked
jobs point to. Fictional people and jobs."""

from uuid import uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.career_paths.service import rank
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.today.test_today import fresh_email, job_ids, post_jobs

URL = "/api/v1/career-paths"


def test_rank_suggests_a_path_only_with_both_a_story_and_a_job() -> None:
    ranked = rank(["Built FastAPI services."], ["Spark and Airflow", "SQL warehouse"])
    assert [(p.path, p.stories, p.jobs) for p in ranked] == [
        ("Backend", 1, 0),
        ("Data", 0, 2),
        ("Applied AI", 0, 0),
    ]


def test_rank_ignores_plain_english() -> None:
    plain = [
        "You will go above and beyond for our guests.",
        "Ready to go and help the rest of the team in the warehouse.",
        "Experience with analytics a plus.",
        "Give 5 ml doses twice a day.",
        "Start in spring 2027; a spark of curiosity helps; bring a rag.",
    ]
    assert {(p.stories, p.jobs) for p in rank(plain, plain)} == {(0, 0)}


def test_rank_still_finds_the_tech_names() -> None:
    jobs = ["We build REST APIs in Go.", "Our data warehouse runs on Spark.", "You ship ML models."]
    assert {p.path: p.jobs for p in rank([], jobs)} == {"Backend": 1, "Data": 1, "Applied AI": 1}


@pytest.mark.anyio
async def test_l5_counts_confirmed_stories_and_open_tracked_jobs(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    jobs = {
        "pipes": "Airflow and SQL pipelines.",
        "lake": "Spark on the warehouse.",
        "api": "FastAPI microservices.",
        "gone": "PyTorch models.",
    }
    await post_jobs(ingest_pool, marker, {name: ({"text": text}, 5) for name, text in jobs.items()})
    with signed_in_client(fresh_email()) as client:
        ids = job_ids(client, marker)
        for name in jobs:
            client.post("/api/v1/applications", json={"job_id": ids[name]})
        tracked = client.get("/api/v1/applications").json()["items"]
        gone = next(a for a in tracked if a["job"]["id"] == ids["gone"])
        client.patch(
            f"/api/v1/applications/{gone['id']}",
            json={"stage": "rejected"},
            headers={"If-Match": f'"{gone["version"]}"'},
        )
        client.post(
            "/api/v1/evidence", json={"action": "Built nightly Spark jobs.", "skills": ["SQL"]}
        )
        draft = client.post("/api/v1/evidence", json={"action": "Trained PyTorch models."}).json()
        client.patch(
            f"/api/v1/evidence/{draft['id']}",
            json={"verified": False},
            headers={"If-Match": f'"{draft["version"]}"'},
        )
        body = client.get(URL).json()
    assert [(p["path"], p["stories"], p["jobs"]) for p in body["paths"]] == [
        ("Data", 1, 2),
        ("Backend", 0, 1),
        ("Applied AI", 0, 0),
    ]
    assert body["best"] == "Data"
    assert [s["name"] for s in body["sources"]] == [
        "O*NET OnLine: occupation details",
        "BLS Occupational Outlook Handbook",
    ]


def test_l5_no_suggestion_without_records(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        body = client.get(URL).json()
    assert body["best"] is None
    assert {p["stories"] + p["jobs"] for p in body["paths"]} == {0}
