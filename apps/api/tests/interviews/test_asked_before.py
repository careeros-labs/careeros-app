"""CO-INT-05: questions asked before at the same company, from the person's OWN round debriefs,
newest first, in the prep plan for the next round there. Fictional people and jobs."""

from datetime import UTC, datetime, timedelta

import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.interviews.test_rounds import add, applications, at
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.today.test_today import fresh_email

pytestmark = pytest.mark.anyio
NOW = datetime.now(UTC)


def debrief(client, round_id: str, questions: str) -> None:  # type: ignore[no-untyped-def]
    answer = client.patch(
        f"/api/v1/rounds/{round_id}",
        json={"debrief": {"questions": questions}},
        headers={"If-Match": "1"},
    )
    assert answer.status_code == 200, answer.text


async def test_co_int_05_prep_lists_questions_asked_before_at_the_same_company(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    here = await seed(ingest_pool)  # three jobs at one company
    elsewhere = await seed(ingest_pool)  # another company
    with signed_in_client(fresh_email()) as client:
        first, second, third = applications(client, here)
        other = applications(client, elsewhere)[0]
        older = add(client, first["id"], starts_at=at(NOW - timedelta(days=20)), ends_at=None)
        newer = add(
            client,
            second["id"],
            round_type="client_technical",
            starts_at=at(NOW - timedelta(days=5)),
            ends_at=None,
        )
        away = add(client, other["id"], starts_at=at(NOW - timedelta(days=3)), ends_at=None)
        debrief(
            client, older["id"], "How do you size Kafka partitions?\n\n  Tell me about a hard bug. "
        )
        debrief(client, newer["id"], "How would you test a pipeline?")
        debrief(client, away["id"], "Elsewhere question")
        coming = add(client, third["id"], starts_at=at(NOW + timedelta(days=7)), ends_at=None)
        prep = client.get(f"/api/v1/rounds/{coming['id']}/prep", params={"minutes": 30}).json()
    asked = [(a["question"], a["job_title"]) for a in prep["asked_before"]]
    assert asked == [
        ("How would you test a pipeline?", second["job"]["title"]),
        ("How do you size Kafka partitions?", first["job"]["title"]),
        ("Tell me about a hard bug.", first["job"]["title"]),
    ]
    asked_at = datetime.fromisoformat(prep["asked_before"][0]["asked_at"])
    assert abs(asked_at - (NOW - timedelta(days=5))) < timedelta(seconds=1)
    assert prep["asked_before"][0]["round_type"] == "client_technical"


async def test_co_int_05_another_persons_debriefs_never_show(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as one:
        theirs = applications(one, marker)[0]
        past = add(one, theirs["id"], starts_at=at(NOW - timedelta(days=4)), ends_at=None)
        debrief(one, past["id"], "Private question")
    with signed_in_client(fresh_email()) as two:
        mine = applications(two, marker)[0]
        coming = add(two, mine["id"], starts_at=at(NOW + timedelta(days=7)), ends_at=None)
        prep = two.get(f"/api/v1/rounds/{coming['id']}/prep", params={"minutes": 30}).json()
    assert prep["asked_before"] == []
