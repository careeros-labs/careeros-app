"""CO-ROLE-04(b) and CO-PORT-03: a project brief for a skill the person has not used yet, tracked
until done; the result becomes a DRAFT story they confirm. Fictional people and skills."""

import json
from datetime import UTC, datetime
from uuid import uuid7

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.account.service import build_export
from careeros_api.identity import Principal
from tests.account.test_export_coverage import KEK
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.today.test_today import fresh_email

URL = "/api/v1/projects/briefs"
ANSWERS = {
    "built": "A daily pipeline that loads city 311 calls.",
    "tools_how": "Kafka topics per call type, read by a small consumer.",
    "result": "Loads in 4 minutes; 2% of rows dropped as duplicates.",
}


def test_co_role_04_a_brief_comes_from_the_skill_family_template(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        made = client.post(URL, json={"skill": "Kafka"})
        again = client.post(URL, json={"skill": " kafka "})
        other = client.post(URL, json={"skill": "Cobol"}).json()
        listed = client.get(URL).json()["items"]
    assert (made.status_code, again.status_code) == (201, 200)
    brief = made.json()
    assert again.json()["id"] == brief["id"]
    assert (brief["skill"], brief["status"], brief["hours"]) == ("Kafka", "planned", 12)
    assert "Kafka" in brief["goal"]
    assert len(brief["steps"]) == 5
    assert all("{skill}" not in step for step in brief["steps"])
    assert brief["show"]
    assert brief["evidence_id"] is None
    assert (len(other["steps"]), other["hours"]) == (4, 8)  # no family: the general brief
    assert [b["skill"] for b in listed] == ["Cobol", "Kafka"]  # newest first


def test_co_port_03_status_changes_need_the_current_version(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        brief = client.post(URL, json={"skill": "Terraform"}).json()
        moved = client.patch(
            f"{URL}/{brief['id']}", json={"status": "in_progress"}, headers={"If-Match": '"1"'}
        )
        stale = client.patch(
            f"{URL}/{brief['id']}", json={"status": "planned"}, headers={"If-Match": '"1"'}
        )
        done_by_patch = client.patch(
            f"{URL}/{brief['id']}", json={"status": "done"}, headers={"If-Match": '"2"'}
        )
    assert (moved.status_code, moved.json()["status"], moved.json()["version"]) == (
        200,
        "in_progress",
        2,
    )
    assert stale.status_code == 409
    assert done_by_patch.status_code == 422  # done only with a result, through /done


def test_co_port_03_done_makes_a_draft_story_once(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        brief = client.post(URL, json={"skill": "Kafka"}).json()
        missing = client.post(f"{URL}/{brief['id']}/done", json={"built": "x", "tools_how": "y"})
        done = client.post(f"{URL}/{brief['id']}/done", json=ANSWERS)
        twice = client.post(f"{URL}/{brief['id']}/done", json=ANSWERS)
        bank = client.get("/api/v1/evidence").json()
    assert missing.status_code == 422
    assert done.status_code == 200, done.text
    assert (done.json()["status"], done.json()["version"]) == ("done", 2)
    assert twice.status_code == 409
    [story] = bank["items"]
    assert story["id"] == done.json()["evidence_id"]
    assert (story["verified"], story["skills"], story["built"]) == (
        False,
        ["Kafka"],
        ANSWERS["built"],
    )
    assert {p["skill"]: p["level"] for p in bank["proof"]}.get("Kafka") != "proven"


def test_co_port_03_briefs_are_private_to_the_person(world: World) -> None:
    with signed_in_client(fresh_email()) as owner:
        brief = owner.post(URL, json={"skill": "Airflow"}).json()
    with signed_in_client(fresh_email()) as other:
        listed = other.get(URL).json()["items"]
        moved = other.patch(
            f"{URL}/{brief['id']}", json={"status": "in_progress"}, headers={"If-Match": '"1"'}
        )
        done = other.post(f"{URL}/{brief['id']}/done", json=ANSWERS)
    assert listed == []
    assert (moved.status_code, done.status_code) == (404, 404)


def test_co_port_03_a_brief_can_be_removed_and_its_story_stays(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        brief = client.post(URL, json={"skill": "Kafka"}).json()
        client.post(f"{URL}/{brief['id']}/done", json=ANSWERS)
        with signed_in_client(fresh_email()) as other:
            theirs = other.delete(f"{URL}/{brief['id']}")
        removed = client.delete(f"{URL}/{brief['id']}")
        again = client.delete(f"{URL}/{brief['id']}")
        listed = client.get(URL).json()["items"]
        stories = client.get("/api/v1/evidence").json()["items"]
    assert (theirs.status_code, removed.status_code, again.status_code) == (404, 204, 404)
    assert listed == []
    assert [s["skills"] for s in stories] == [["Kafka"]]


@pytest.mark.anyio
async def test_co_port_03_export_holds_the_briefs(
    app_pool: AsyncConnectionPool, world: World
) -> None:
    skill = f"Zq{uuid7().hex[-8:]}"
    with signed_in_client("ravi@example.com") as client:
        assert client.post(URL, json={"skill": skill}).status_code == 201
    who = Principal(world.ravi.user_id, world.ravi.workspace_id, b"")
    data = json.loads(await build_export(app_pool, KEK, who, datetime.now(UTC)))
    assert skill in [brief["skill"] for brief in data["project_briefs"]]
