"""Job detail shows the skills a posting asks for, split into required and nice-to-have, and
"I have this" adds one to the person's profile skills. Fictional data only."""

from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.main import create_app
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.support.client import signed_in_client
from tests.today.test_today import job_ids, post_jobs

pytestmark = pytest.mark.anyio

ADD = "/api/v1/profiles/default/skills"
TEXT = "Requirements:\nPython and Kafka.\nNice to have:\nSnowflake."


def new_email() -> str:
    return f"skills-{uuid7().hex[-10:]}@example.com"


def profile_with(client: TestClient, skills: list[str]) -> str:
    profile = client.post("/api/v1/profiles", json={"name": "Ravi"}).json()
    put = client.put(f"/api/v1/profiles/{profile['id']}/preferences", json={"skills": skills})
    assert put.status_code == 200, put.text
    profile_id: str = profile["id"]
    return profile_id


async def test_co_ing_12_detail_splits_skills_and_i_have_this_adds_one(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = f"sk{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, {"one": ({"text": f"\n{TEXT}"}, 2)})
    with signed_in_client(new_email()) as client:
        job = job_ids(client, marker)["one"]
        profile = profile_with(client, ["python"])
        skills = client.get(f"/api/v1/jobs/{job}").json()["skills"]
        assert [(s["name"], s["have"]) for s in skills["required"]] == [
            ("Python", True),
            ("Kafka", False),
        ]
        assert skills["required"][1]["quote"] == "Python and Kafka."
        assert [s["name"] for s in skills["nice_to_have"]] == ["Snowflake"]
        assert skills["summary"] == "You match 1 of 2 required skills and 0 of 1 nice-to-have."

        added = client.post(ADD, json={"skill": " Kafka "})
        assert added.status_code == 200, added.text
        assert added.json() == {"skills": ["python", "Kafka"]}
        assert client.post(ADD, json={"skill": "kafka"}).json() == {"skills": ["python", "Kafka"]}
        after = client.get(f"/api/v1/jobs/{job}").json()["skills"]
        prefs = client.get(f"/api/v1/profiles/{profile}/preferences").json()
    assert after["summary"] == "You match 2 of 2 required skills and 0 of 1 nice-to-have."
    assert prefs["skills"] == ["python", "Kafka"]


async def test_adding_a_skill_needs_a_profile_and_a_name(world: World) -> None:
    with signed_in_client(new_email()) as client:
        none = client.post(ADD, json={"skill": "Kafka"})
        assert none.status_code == 404
        profile_with(client, [f"s{n}" for n in range(100)])
        full = client.post(ADD, json={"skill": "Kafka"})
        empty = client.post(ADD, json={"skill": "  "})
    assert full.status_code == 422
    assert empty.status_code == 422


async def test_adding_a_skill_changes_only_your_own_profile(world: World) -> None:
    meera = new_email()
    with signed_in_client(meera) as client:
        meeras = profile_with(client, ["sql"])
    with signed_in_client(new_email()) as ravi:
        profile_with(ravi, [])
        assert ravi.post(ADD, json={"skill": "Kafka"}).json() == {"skills": ["Kafka"]}
        assert ravi.get(f"/api/v1/profiles/{meeras}/preferences").status_code == 404
    with signed_in_client(meera) as client:
        assert client.get(f"/api/v1/profiles/{meeras}/preferences").json()["skills"] == ["sql"]


async def test_adding_a_skill_needs_sign_in(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        response = client.post(ADD, json={"skill": "Kafka"})
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"
