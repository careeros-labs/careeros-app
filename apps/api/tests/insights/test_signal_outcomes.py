"""J6 signal -> outcome log: for each signal shown on a job, what followed the applications sent
(reply, interview, offer). Read only; small numbers stay "x of n"."""

from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.jobs.test_open_to_you import save_status
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.today.test_today import EXCELLENT, fresh_email, job_ids, post_jobs, wants_zebra_jobs

pytestmark = pytest.mark.anyio

URL = "/api/v1/insights/signals"


def apply_and_move(client: TestClient, job_id: str, *stages: str) -> None:
    app = client.post("/api/v1/applications", json={"job_id": job_id}).json()
    for stage in ("applied", *stages):
        now = client.get(f"/api/v1/applications/{app['id']}").json()
        moved = client.patch(
            f"/api/v1/applications/{app['id']}",
            json={"stage": stage},
            headers={"If-Match": f'"{now["version"]}"'},
        )
        assert moved.status_code == 200, moved.text


async def test_j6_groups_what_followed_by_the_fit_and_the_poster_of_each_job(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    senior = "Senior Zebra Keeper"
    await post_jobs(
        ingest_pool,
        marker,
        {
            "e1": ({**EXCELLENT, "title": senior}, 1),
            "e2": ({**EXCELLENT, "title": senior}, 2),
            "f1": ({"title": "Llama Groomer"}, 3),
        },
    )
    with signed_in_client(fresh_email()) as client:
        wants_zebra_jobs(client, marker)
        ids = job_ids(client, marker)
        apply_and_move(client, ids["e1"], "screening", "interview")
        apply_and_move(client, ids["e2"])
        apply_and_move(client, ids["f1"], "rejected")  # a "no" is still an answer
        body = client.get(URL).json()
    assert (body["days"], body["applications"]) == (90, 3)
    fit = next(s for s in body["signals"] if s["signal"] == "fit")
    groups = {g["value"]: g for g in fit["groups"]}
    # Pay and work status unknown: Good under fit-4 (Excellent needs everything known).
    assert groups["good"]["sent"] == 2
    assert groups["good"]["reply"]["text"] == "1 of 2"
    assert groups["good"]["interview"]["text"] == "1 of 2"
    assert groups["good"]["offer"]["text"] == "0 of 2"
    low_or_fair = [g for v, g in groups.items() if v != "good"]
    assert [(g["sent"], g["reply"]["text"]) for g in low_or_fair] == [(1, "1 of 1")]
    poster = next(s for s in body["signals"] if s["signal"] == "poster")
    assert {g["value"]: g["sent"] for g in poster["groups"]} == {"employer": 3}
    assert body["note"].startswith("Fit is scored with your profile as it is now")


async def test_j6_a_job_not_open_to_you_has_its_own_fit_group(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool, java_text="Spring Boot. US citizens only.")
    with signed_in_client(fresh_email()) as client:
        save_status(client, "green_card")
        found = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        java = next(i for i in found if i["title"].startswith("Java"))
        apply_and_move(client, java["id"])
        body = client.get(URL).json()
    fit = next(s for s in body["signals"] if s["signal"] == "fit")
    assert [(g["value"], g["label"]) for g in fit["groups"]] == [("not_open", "Not open to you")]


def test_j6_nothing_sent_means_empty_groups(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        body = client.get(URL, params={"days": 30}).json()
    assert body["applications"] == 0
    assert all(s["groups"] == [] for s in body["signals"])
