"""CO-ANS-05: EEO answers are voluntary. The default is "decline"; the person may choose "use my
answers" or "ask me each time". EEO data never reaches matching, ranking or AI. Fictional people."""

from pathlib import Path
from typing import Any

from tests.conftest import World
from tests.profile.test_answers import MATCH, answers_url, question
from tests.profile.test_contact import new_profile, person


def policy_url(profile_id: str) -> str:
    return f"/api/v1/profiles/{profile_id}/eeo-policy"


GENDER = question("Gender", "select", ["Male", "Female", "Decline To Self Identify"])
VETERAN = question(
    "Veteran status",
    "select",
    ["I am a veteran", "I am not a veteran", "I don't wish to answer"],
)


def matched(client: Any) -> list[dict[str, Any]]:
    answer = client.post(MATCH, json={"questions": [GENDER, VETERAN]})
    assert answer.status_code == 200, answer.text
    items: list[dict[str, Any]] = answer.json()["items"]
    return items


def test_co_ans_05_decline_is_the_default_even_with_a_saved_answer(world: World) -> None:
    with person("ravi.eeo1@example.com") as client:
        profile_id = new_profile(client)
        first = client.get(policy_url(profile_id))
        saved = client.put(
            answers_url(profile_id, "eeo_gender"), json={"answer": "Male", "consent": True}
        )
        assert saved.status_code == 200, saved.text
        gender, veteran = matched(client)
    assert first.status_code == 200
    assert first.json() == {"share_policy": "always_decline"}
    assert (gender["status"], gender["value"], gender["eeo"]) == (
        "filled",
        "Decline To Self Identify",
        "declined",
    )
    assert (veteran["value"], veteran["eeo"]) == ("I don't wish to answer", "declined")


def test_co_ans_05_use_my_answers_and_ask_me_each_time(world: World) -> None:
    with person("ravi.eeo2@example.com") as client:
        profile_id = new_profile(client)
        client.put(answers_url(profile_id, "eeo_gender"), json={"answer": "Male", "consent": True})
        mine = client.put(policy_url(profile_id), json={"share_policy": "use_my_answers"})
        used = matched(client)
        ask = client.put(policy_url(profile_id), json={"share_policy": "ask_me_each_time"})
        asked = matched(client)
        bad = client.put(policy_url(profile_id), json={"share_policy": "always_share"})
        kept = client.get(policy_url(profile_id))
    assert mine.json() == {"share_policy": "use_my_answers"}
    gender, veteran = used
    assert (gender["status"], gender["value"], gender["eeo"]) == ("filled", "Male", "mine")
    # No saved veteran answer: nothing is chosen for the person.
    assert (veteran["status"], veteran["reason"]) == ("needs_answer", "no_saved_answer")
    assert ask.status_code == 200
    assert [(i["status"], i["value"], i["eeo"]) for i in asked] == [
        ("needs_answer", None, "ask"),
        ("needs_answer", None, "ask"),
    ]
    assert bad.status_code == 422
    assert kept.json() == {"share_policy": "ask_me_each_time"}


def test_co_ans_05_no_decline_option_means_the_person_answers(world: World) -> None:
    with person("ravi.eeo3@example.com") as client:
        new_profile(client)
        free = client.post(MATCH, json={"questions": [question("Gender")]}).json()["items"][0]
    # Nothing was declined: the person answers it, so it never shows as "Declined".
    assert (free["status"], free["value"], free["eeo"]) == ("needs_answer", None, "ask")


def test_co_ans_05_the_federal_disability_forms_decline_option_is_found(world: World) -> None:
    # CC-305's own three options, as most US forms ask the disability question.
    options = [
        "Yes, I have a disability (or previously had a disability)",
        "No, I do not have a disability and have not had one in the past",
        "I do not want to answer",
    ]
    with person("ravi.eeo5@example.com") as client:
        new_profile(client)
        asked = question("Voluntary self-identification of disability", "select", options)
        item = client.post(MATCH, json={"questions": [asked]}).json()["items"][0]
    assert (item["status"], item["value"], item["eeo"]) == (
        "filled",
        "I do not want to answer",
        "declined",
    )


def test_co_ans_05_someone_elses_profile_is_not_found(world: World) -> None:
    with person("ravi.eeo4@example.com") as client:
        profile_id = new_profile(client)
    with person("meera.eeo4@example.com") as other:
        assert other.get(policy_url(profile_id)).status_code == 404
        put = other.put(policy_url(profile_id), json={"share_policy": "use_my_answers"})
        assert put.status_code == 404


def test_co_ans_05_eeo_never_reaches_matching_ranking_or_ai() -> None:
    # The answer bank and the form filler are the only places that may name an EEO key.
    root = Path(__file__).resolve().parents[2] / "src" / "careeros_api"
    for folder in ("matching", "ai", "tailor", "roles", "jobs", "insights", "evidence"):
        for path in (root / folder).rglob("*.py"):
            assert "eeo" not in path.read_text().lower(), path
