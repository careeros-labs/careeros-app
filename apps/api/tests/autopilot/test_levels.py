"""Per-task autonomy levels (CO-AUTO-01; book product/requirements.md line 541, research/notes/
strategy/autopilot.md Q6). Fictional people only."""

from typing import get_args

import pytest

from careeros_api.autopilot.levels import ALLOWED, CEILING, DEFAULT, TASKS
from careeros_api.mailrules import Category
from tests.autopilot.test_runs import fresh_email
from tests.support.client import signed_in_client

URL = "/api/v1/autopilot/levels"
SENSITIVE = ("email_offer", "email_document_request", "email_vendor_requirement", "cold_outreach")


def test_co_auto_01_every_task_has_a_default_within_its_ceiling() -> None:
    assert set(DEFAULT) == set(CEILING) == set(TASKS)
    assert all(0 <= DEFAULT[t] <= CEILING[t] <= 4 for t in TASKS)


def test_co_auto_03_without_evidence_a_task_goes_no_higher_than_its_default_or_l1() -> None:
    assert all(ALLOWED[t] == min(CEILING[t], max(DEFAULT[t], 1)) for t in TASKS)
    assert ALLOWED["pick"] == ALLOWED["tailor"] == ALLOWED["apply_greenhouse_lever_ashby"] == 1


def test_co_auto_01_the_fixed_ceilings_never_move() -> None:
    assert all(CEILING[t] <= 1 for t in SENSITIVE)
    assert CEILING["apply_other"] == 0  # needs a password the person did not approve
    # Anything that leaves in the person's name starts at most at L1 (Careful).
    for task in (
        "cover_letter",
        "apply_greenhouse_lever_ashby",
        "follow_up",
        "email_recruiter_outreach",
    ):
        assert DEFAULT[task] <= 1
    mail = {t for t in TASKS if t.startswith("email_")}
    assert mail == {f"email_{c}" for c in get_args(Category)}


def test_co_auto_01_needs_sign_in(admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        client.cookies.clear()
        assert client.get(URL).status_code == 401
        assert client.put(f"{URL}/find", json={"level": 1}).status_code == 401


def test_co_auto_01_a_set_level_round_trips_and_is_private(admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        first = {t["task"]: t for t in client.get(URL).json()["tasks"]}
        assert set(first) == set(TASKS)
        assert first["pick"]["level"] == first["pick"]["default"] == DEFAULT["pick"]
        assert first["pick"]["ceiling"] == CEILING["pick"]
        assert first["pick"]["allowed"] == ALLOWED["pick"]
        assert first["pick"]["label"]
        done = client.put(f"{URL}/pick", json={"level": 0})
        assert done.status_code == 200, done.text
        assert done.json()["level"] == 0
        assert client.put(f"{URL}/pick", json={"level": 1}).status_code == 200
        assert client.put(f"{URL}/find", json={"level": 2}).status_code == 200
        mine = {t["task"]: t for t in client.get(URL).json()["tasks"]}
        assert mine["pick"]["level"] == 1
        assert mine["find"]["level"] == 2
        assert mine["tailor"]["level"] == DEFAULT["tailor"]
        with signed_in_client(fresh_email()) as other:
            theirs = {t["task"]: t for t in other.get(URL).json()["tasks"]}
        assert theirs["pick"]["level"] == DEFAULT["pick"]


@pytest.mark.parametrize("task", ["cold_outreach", "email_offer", "apply_other", "pick"])
def test_co_auto_01_above_the_ceiling_is_refused_and_changes_nothing(
    admin_db: str, task: str
) -> None:
    with signed_in_client(fresh_email()) as client:
        refused = client.put(f"{URL}/{task}", json={"level": CEILING[task] + 1})
        unknown = client.put(f"{URL}/no_such_task", json={"level": 0})
        after = {t["task"]: t for t in client.get(URL).json()["tasks"]}
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "level_above_ceiling"
    assert unknown.status_code == 404
    assert after[task]["level"] == DEFAULT[task]


@pytest.mark.parametrize("task", ["pick", "tailor", "apply_greenhouse_lever_ashby"])
def test_co_auto_03_a_brand_new_account_cannot_raise_a_task_above_l1(
    admin_db: str, task: str
) -> None:
    with signed_in_client(fresh_email()) as client:
        refused = client.put(f"{URL}/{task}", json={"level": 3})
        after = {t["task"]: t for t in client.get(URL).json()["tasks"]}
    assert refused.status_code == 422
    assert refused.json()["error"]["code"] == "level_needs_evidence"
    assert refused.json()["error"]["details"]["allowed"] == ALLOWED[task]
    assert after[task]["level"] == DEFAULT[task]
