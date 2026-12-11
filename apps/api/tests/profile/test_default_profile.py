"""CO-PROF-04: several profiles, one default, and the person chooses which. Fictional people."""

from concurrent.futures import ThreadPoolExecutor
from typing import Any

from tests.conftest import World
from tests.profile.test_answers import MATCH, answers_url, question
from tests.profile.test_contact import new_profile, person


def defaults(client: Any) -> dict[str, bool]:
    return {p["id"]: p["is_default"] for p in client.get("/api/v1/profiles").json()}


def test_co_prof_04_another_profile_can_become_the_default(world: World) -> None:
    with person("ravi.prof04a@example.com") as client:
        first = new_profile(client, "Data roles")
        second = new_profile(client, "Java roles")
        before = defaults(client)
        made = client.post(f"/api/v1/profiles/{second}/default")
        after = defaults(client)
        again = client.post(f"/api/v1/profiles/{second}/default")
        back = client.post(f"/api/v1/profiles/{first}/default")
        last = defaults(client)
    assert before == {first: True, second: False}
    assert made.status_code == 200, made.text
    assert (made.json()["id"], made.json()["is_default"]) == (second, True)
    assert after == {first: False, second: True}
    assert again.status_code == 200  # already the default: nothing changes
    assert back.status_code == 200
    assert last == {first: True, second: False}


def test_co_prof_04_forms_use_the_new_defaults_answers(world: World) -> None:
    notice = question("What is your notice period?")
    with person("ravi.prof04b@example.com") as client:
        first = new_profile(client, "Data roles")
        second = new_profile(client, "Java roles")
        client.put(answers_url(first, "notice_period"), json={"answer": "Two weeks"})
        client.put(answers_url(second, "notice_period"), json={"answer": "Ten days"})
        before = client.post(MATCH, json={"questions": [notice]}).json()["items"][0]
        client.post(f"/api/v1/profiles/{second}/default")
        after = client.post(MATCH, json={"questions": [notice]}).json()["items"][0]
    assert (before["value"], after["value"]) == ("Two weeks", "Ten days")


def test_co_prof_04_someone_elses_profile_never_becomes_your_default(world: World) -> None:
    with person("ravi.prof04c@example.com") as ravi:
        ravis = new_profile(ravi)
    with person("meera.prof04c@example.com") as meera:
        meeras = new_profile(meera)
        taken = meera.post(f"/api/v1/profiles/{ravis}/default")
        hers = defaults(meera)
    with person("ravi.prof04c@example.com") as ravi:
        still = defaults(ravi)
    assert taken.status_code == 404
    assert hers == {meeras: True}
    assert still == {ravis: True}


def test_co_prof_04_two_clicks_at_once_never_fail(world: World) -> None:
    # Two "make default" calls at the same moment: the second waits for the first, never a 500.
    with person("ravi.prof04d@example.com") as client:
        first = new_profile(client, "Data roles")
        second = new_profile(client, "Java roles")
        with ThreadPoolExecutor(max_workers=2) as pool:
            for _ in range(15):
                calls = [
                    pool.submit(client.post, f"/api/v1/profiles/{p}/default")
                    for p in (first, second)
                ]
                assert [c.result().status_code for c in calls] == [200, 200]
        final = defaults(client)
    assert sorted(final.values()) == [False, True]
