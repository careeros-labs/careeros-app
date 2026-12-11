"""CO-EVAL-06: "Learn later" and "Not for me" on a gap row, one answer per skill. Fictional
people only."""

from tests.activity.test_action_events import logged, me
from tests.conftest import World
from tests.roles.test_rubrics import job_with
from tests.support.client import signed_in_client
from tests.today.test_today import fresh_email

URL = "/api/v1/me/skill-plans"


def test_co_eval_06_an_answer_is_per_skill_and_shows_on_every_rubric(
    world: World, admin_db: str
) -> None:
    with signed_in_client(fresh_email()) as client:
        user_id, _ = me(client)
        empty = client.get(URL).json()
        made = client.put(f"{URL}/Kafka", json={"plan": "learn_later"})
        changed = client.put(f"{URL}/Kafka", json={"plan": "not_for_me"})
        job_id = job_with(client, "kafka-plan", "Strong SQL and Kafka are required.")
        rubric = client.get(f"/api/v1/jobs/{job_id}/rubric").json()
        listed = client.get(URL).json()
        cleared = client.put(f"{URL}/Kafka", json={"plan": None}).json()
        after = client.get(URL).json()
        client.cookies.clear()
        signed_out = client.get(URL)
    with signed_in_client("meera@example.com") as meera:
        hers = meera.get(URL).json()
    assert empty == {"items": []}
    assert made.status_code == 200, made.text
    assert made.json()["plan"] == "learn_later"
    assert changed.status_code == 200
    assert changed.json()["plan"] == "not_for_me"
    by_name = {p["name"].casefold(): p for p in rubric["priorities"]}
    assert by_name["kafka"]["skill_plan"] == "not_for_me"
    assert by_name["sql"]["skill_plan"] is None
    assert [(p["skill"], p["plan"]) for p in listed["items"]] == [("Kafka", "not_for_me")]
    assert cleared == {"skill": "Kafka", "plan": None, "updated_at": None}
    assert after == {"items": []}
    assert signed_out.status_code == 401
    assert hers == {"items": []}
    actions = [e["data"] for e in logged(admin_db, user_id) if e["type"] == "gap.action"]
    assert [a["plan"] for a in actions] == ["learn_later", "not_for_me", None]
    assert {a["skill"] for a in actions} == {"Kafka"}


def test_co_eval_06_a_wrong_plan_or_an_empty_skill_is_refused(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        assert client.put(f"{URL}/Kafka", json={"plan": "someday"}).status_code == 422
        assert client.put(f"{URL}/{'k' * 81}", json={"plan": "learn_later"}).status_code == 422
