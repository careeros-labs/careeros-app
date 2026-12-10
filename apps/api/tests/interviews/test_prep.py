"""A prep plan for one round, sized to the time the person has. Fixed steps: no AI, no claims."""

from datetime import UTC, datetime, timedelta
from typing import get_args
from uuid import uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.interviews.prep import MINUTES, Minutes, plan
from careeros_api.interviews.schemas import RoundType
from tests.conftest import World
from tests.interviews.test_rounds import add, applications, at
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

NEXT_WEEK = datetime.now(UTC) + timedelta(days=7)


@pytest.mark.parametrize("minutes", MINUTES)
@pytest.mark.parametrize("round_type", get_args(RoundType))
def test_interview_prep_steps_add_up_to_the_time_chosen(
    minutes: Minutes, round_type: RoundType
) -> None:
    steps, ask_them = plan(minutes, round_type)
    assert sum(step.minutes for step in steps) == minutes
    assert all(step.minutes > 0 and step.step and step.detail for step in steps)
    assert ask_them


async def test_interview_prep_for_a_round_fits_the_round_type(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        made = add(client, app["id"], starts_at=at(NEXT_WEEK), ends_at=None)
        short = client.get(f"/api/v1/rounds/{made['id']}/prep", params={"minutes": 10})
        long = client.get(f"/api/v1/rounds/{made['id']}/prep", params={"minutes": 180})
    assert (short.status_code, long.status_code) == (200, 200)
    body = short.json()
    assert body["minutes"] == 10
    assert body["hidden"] is False
    assert sum(step["minutes"] for step in body["steps"]) == 10
    # a vendor screen is a recruiter-style call: ask about the next steps
    assert body["ask_them"][0] == "What are the next steps and the timeline?"
    assert len(long.json()["steps"]) > len(body["steps"])


async def test_interview_prep_only_for_the_fixed_lengths(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        made = add(client, app["id"], starts_at=at(NEXT_WEEK), ends_at=None)
        answers = [
            client.get(f"/api/v1/rounds/{made['id']}/prep", params={"minutes": m})
            for m in (0, 45, 600, "ten")
        ]
        missing = client.get(f"/api/v1/rounds/{made['id']}/prep")
    assert [a.status_code for a in answers] == [422] * 4
    assert missing.status_code == 422


async def test_co_int_07_no_prep_while_the_interview_is_on(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    now = datetime.now(UTC)
    with signed_in_client("ravi@example.com") as client:
        app = applications(client, marker)[0]
        live = add(client, app["id"], starts_at=at(now - timedelta(minutes=10)), ends_at=None)
        body = client.get(f"/api/v1/rounds/{live['id']}/prep", params={"minutes": 30}).json()
    assert body["hidden"] is True
    assert (body["steps"], body["ask_them"]) == ([], [])


def test_interview_prep_needs_sign_in(admin_db: str) -> None:
    with signed_in_client("ravi@example.com") as client:
        client.cookies.clear()
        answer = client.get(f"/api/v1/rounds/{uuid7()}/prep", params={"minutes": 30})
    assert answer.status_code == 401


async def test_h7_another_person_gets_no_prep_for_my_round(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client("ravi@example.com") as ravi:
        app = applications(ravi, marker)[0]
        made = add(ravi, app["id"], starts_at=at(NEXT_WEEK), ends_at=None)
    with signed_in_client("meera@example.com") as meera:
        answer = meera.get(f"/api/v1/rounds/{made['id']}/prep", params={"minutes": 30})
    assert answer.status_code == 404
