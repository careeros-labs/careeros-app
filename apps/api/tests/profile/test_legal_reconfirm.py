"""Re-confirming the legal core (CO-ANS-09, extends CO-AUTO-11): a legal answer or the work status
not confirmed for 90 days, or older than a change of the work status, is "needs re-confirm" and no
filler uses it (answer bank, bench card, reply drafts, Word file) until the person taps "still
true". Ordinary answers never expire. Every person is fictional."""

from typing import Any

import psycopg
from fastapi.testclient import TestClient

from tests.conftest import World
from tests.profile.test_answers import MATCH, answers_url, question
from tests.profile.test_contact import new_profile, person
from tests.today.test_today import fresh_email

CONFIRM = "/api/v1/me/legal/confirm"
QUESTIONS = [
    question("Are you a U.S. citizen?", "radio", ["Yes", "No"]),
    question("When can you start?"),
]


def save(client: TestClient, profile_id: str, key: str, answer: Any, legal: bool = True) -> None:
    body = {"answer": answer, **({"consent": True} if legal else {})}
    saved = client.put(answers_url(profile_id, key), json=body)
    assert saved.status_code == 200, saved.text


def age(admin_db: str, profile_id: str, days: int) -> None:
    """Moves every saved fact of the profile `days` back in time."""
    with psycopg.connect(admin_db, autocommit=True) as conn:
        conn.execute(
            "UPDATE profile_facts SET created_at = created_at - make_interval(days => %s)"
            " WHERE profile_id = %s",
            (days, profile_id),
        )


def matched(client: TestClient) -> list[tuple[str, str | None, bool]]:
    items = client.post(MATCH, json={"questions": QUESTIONS}).json()["items"]
    return [(i["status"], i["value"], i["needs_reconfirm"]) for i in items]


def test_co_ans_09_after_90_days_a_legal_answer_waits_for_still_true(
    world: World, admin_db: str
) -> None:
    with person(fresh_email()) as client:
        profile_id = new_profile(client)
        save(client, profile_id, "us_citizen", False)
        save(client, profile_id, "start_date", "Two weeks after an offer", legal=False)
        fresh = matched(client)
        today_fresh = client.get("/api/v1/today").json()["legal_reconfirm"]
        age(admin_db, profile_id, 91)
        old = matched(client)
        today_old = client.get("/api/v1/today").json()["legal_reconfirm"]
        confirmed = client.post(CONFIRM)
        again = matched(client)
        today_again = client.get("/api/v1/today").json()["legal_reconfirm"]
    assert fresh == [("filled", "No", False), ("filled", "Two weeks after an offer", False)]
    assert today_fresh is None
    # The legal answer waits; the ordinary one never expires.
    assert old == [("needs_answer", None, True), ("filled", "Two weeks after an offer", False)]
    assert today_old["items"] == ["Are you a US citizen?"]
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["items"] == []
    assert again == fresh
    assert today_again is None


def test_co_ans_09_an_old_work_status_is_not_stated_on_the_card(
    world: World, admin_db: str
) -> None:
    with person(fresh_email()) as client:
        profile_id = new_profile(client)
        prefs = {"work_status": "green_card", "work_status_consent": True}
        assert (
            client.put(f"/api/v1/profiles/{profile_id}/preferences", json=prefs).status_code == 200
        )
        before = client.get("/api/v1/me/bench-card").json()["work_status"]
        age(admin_db, profile_id, 91)
        after = client.get("/api/v1/me/bench-card").json()["work_status"]
        stored = client.get(f"/api/v1/profiles/{profile_id}/preferences").json()["work_status"]
        today = client.get("/api/v1/today").json()["legal_reconfirm"]
        client.post(CONFIRM)
        confirmed = client.get("/api/v1/me/bench-card").json()["work_status"]
    assert before == "Green card holder (US permanent resident)"
    assert after is None  # not stated to a vendor until "still true"
    assert stored == "green_card"  # the person still sees what they saved
    assert today["items"] == ["Your work status"]
    assert confirmed == before


def test_co_ans_09_a_new_work_status_puts_the_older_legal_answers_on_hold(
    world: World, admin_db: str
) -> None:
    with person(fresh_email()) as client:
        profile_id = new_profile(client)
        url = f"/api/v1/profiles/{profile_id}/preferences"
        client.put(url, json={"work_status": "opt", "work_status_consent": True})
        save(client, profile_id, "us_citizen", False)
        age(admin_db, profile_id, 1)  # a day later the status changes
        client.put(url, json={"work_status": "green_card", "work_status_consent": True})
        on_hold = matched(client)
        today = client.get("/api/v1/today").json()["legal_reconfirm"]
        client.post(CONFIRM)
        after = matched(client)
    assert on_hold[0] == ("needs_answer", None, True)
    assert today["items"] == ["Are you a US citizen?"]
    assert after[0] == ("filled", "No", False)


def test_co_ans_09_confirming_without_a_profile_is_404(world: World) -> None:
    with person(fresh_email()) as client:
        assert client.post(CONFIRM).status_code == 404


def test_co_ans_09_saving_the_same_work_status_again_puts_nothing_on_hold(
    world: World, admin_db: str
) -> None:
    with person(fresh_email()) as client:
        profile_id = new_profile(client)
        url = f"/api/v1/profiles/{profile_id}/preferences"
        prefs = {"work_status": "green_card", "work_status_consent": True}
        client.put(url, json=prefs)
        save(client, profile_id, "us_citizen", False)
        age(admin_db, profile_id, 1)
        client.put(url, json=prefs | {"titles": ["Data Engineer"]})  # same status, new titles
        assert matched(client)[0] == ("filled", "No", False)
        assert client.get("/api/v1/today").json()["legal_reconfirm"] is None


def test_co_ans_09_bridge_work_says_the_status_waits_instead_of_asking_to_set_it(
    world: World, admin_db: str
) -> None:
    with person(fresh_email()) as client:
        profile_id = new_profile(client)
        prefs = {"work_status": "green_card", "work_status_consent": True}
        client.put(f"/api/v1/profiles/{profile_id}/preferences", json=prefs)
        age(admin_db, profile_id, 91)
        waiting = client.get("/api/v1/bridge-work").json()
    assert (waiting["work_status_set"], waiting["legal_reconfirm_due"], waiting["items"]) == (
        True,
        True,
        [],
    )
