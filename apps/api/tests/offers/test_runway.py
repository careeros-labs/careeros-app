"""The contract runway: weeks left and a week-by-week plan from fixed rules (no AI)."""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid7

from fastapi.testclient import TestClient

from tests.conftest import World
from tests.offers.test_warm_contacts import contract, someone
from tests.support.client import signed_in_client


def runway(client: TestClient, contract_id: str) -> Any:
    got = client.get(f"/api/v1/contracts/{contract_id}/runway")
    assert got.status_code == 200, got.text
    return got.json()


def now_keys(plan: Any) -> list[str]:
    return [s["key"] for s in plan["steps"] if s["when"] == "now"]


def test_weeks_left_and_the_steps_of_this_week(world: World) -> None:
    with signed_in_client(someone("ravi")) as client:
        seen = {d: runway(client, contract(client, d)["id"]) for d in (49, 50, 35, 21, 7)}
    assert {d: r["weeks_left"] for d, r in seen.items()} == {49: 7, 50: 8, 35: 5, 21: 3, 7: 1}
    assert now_keys(seen[50]) == [
        "extension",
        "tell_vendor",
        "update_resume",
        "saved_searches",
    ]
    assert now_keys(seen[35]) == ["warm_contacts", "apply_weekly"]
    assert now_keys(seen[21]) == ["interviews", "rtr_care"]
    assert now_keys(seen[7]) == ["bridge_work"]
    assert seen[35]["this_week_steps"] == 2
    step = seen[35]["steps"][0]
    assert step["key"] == "extension"
    assert step["why"]
    assert step["path"].startswith("/")
    assert seen[35]["estimates"] == []


def apply_title(plan: Any) -> str:
    return str(next(s["title"] for s in plan["steps"] if s["key"] == "apply_weekly"))


def test_the_apply_step_uses_your_weekly_target_and_never_an_invented_number(world: World) -> None:
    with signed_in_client(someone("ravi")) as client:
        made = contract(client, 35)["id"]
        without = apply_title(runway(client, made))
        client.put("/api/v1/plan", json={"applications_target": 7})
        with_target = apply_title(runway(client, made))
    assert without == "Apply to a few matching jobs this week"
    assert with_target == "Apply to 7 matching jobs this week (your weekly plan)"


def test_a_contract_far_from_its_end_has_no_step_this_week(world: World) -> None:
    with signed_in_client(someone("ravi")) as client:
        got = runway(client, contract(client, 120)["id"])
    assert got["weeks_left"] == 18
    assert got["this_week_steps"] == 0
    assert all(s["when"] == "later" for s in got["steps"])


def test_without_an_end_date_it_asks_for_it(world: World) -> None:
    with signed_in_client(someone("ravi")) as client:
        made = client.post("/api/v1/offers", json={"tax_term": "c2c", "rate_amount": "85"}).json()
        today = datetime.now(UTC).date().isoformat()
        made_contract = client.post(
            f"/api/v1/offers/{made['id']}/accept",
            json={"start_date": today},
            headers={"Idempotency-Key": str(uuid7())},
        ).json()
        got = runway(client, made_contract["id"])
    assert (got["state"], got["weeks_left"], got["steps"]) == ("no_end_date", None, [])
    assert "end date" in got["note"]


def test_an_ended_or_past_contract_has_no_plan(world: World) -> None:
    with signed_in_client(someone("ravi")) as client:
        past = runway(client, contract(client, -3)["id"])
        done = contract(client, 30)
        client.patch(f"/api/v1/contracts/{done['id']}", json={"status": "ended"})
        over = runway(client, done["id"])
    assert (past["state"], past["steps"]) == ("ended", [])
    assert (over["state"], over["steps"]) == ("ended", [])


def test_another_person_gets_404_and_signed_out_gets_401(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        made = contract(ravi, 30)
        with signed_in_client("meera@example.com") as meera:
            theirs = meera.get(f"/api/v1/contracts/{made['id']}/runway")
        ravi.cookies.clear()
        nobody = ravi.get(f"/api/v1/contracts/{made['id']}/runway")
    assert (theirs.status_code, nobody.status_code) == (404, 401)
