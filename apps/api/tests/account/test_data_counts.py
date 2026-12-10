"""CO-UX-11: before a delete, the person sees what goes with it ("41 applications, 3 resumes").
Cheap counts of the person's own rows only. Fictional people and jobs."""

import pytest
from psycopg_pool import AsyncConnectionPool

from tests.conftest import World
from tests.interviews.test_rounds import add, applications
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.today.test_today import fresh_email

pytestmark = pytest.mark.anyio
URL = "/api/v1/me/data-counts"


async def test_co_ux_11_counts_only_the_persons_own_rows(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        apps = applications(client, marker)
        add(client, apps[0]["id"])
        client.post("/api/v1/evidence", json={"action": "Built nightly loads."})
        counts = client.get(URL).json()["items"]
    with signed_in_client(fresh_email()) as other:
        theirs = other.get(URL).json()["items"]
    assert {c["key"]: c["count"] for c in counts} == {
        "applications": 3,
        "interview_rounds": 1,
        "evidence": 1,
    }
    assert [c["label"] for c in counts] == ["applications", "interview round", "story"]
    assert theirs == []  # nothing of anyone else is counted


def test_co_ux_11_counts_need_sign_in(admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        client.cookies.clear()
        assert client.get(URL).status_code == 401
