"""Contract-first starter pack (CO-SRC-07, CO-UX-02; book jobs/collecting.md section 3, 10 Dec):
finishing the welcome saves a few contract searches from the person's own titles and places, once,
and the person may edit them. Fictional people only."""

from uuid import uuid7

import pytest
from fastapi.testclient import TestClient

from careeros_api.jobs.saved.starter import starter_searches
from careeros_api.profile.schemas import Preferences
from tests.conftest import World
from tests.support.client import signed_in_client

SAVED = "/api/v1/saved-searches"
ONBOARDING = "/api/v1/onboarding"


def test_the_pack_has_a_remote_and_a_metro_search_per_title_for_contract_work() -> None:
    prefs = Preferences(titles=["Data Engineer", "ETL Developer"], places=["Dallas, TX"])
    pack = starter_searches(prefs)
    assert [s.name for s in pack] == [
        "Data Engineer, remote contract",
        "Data Engineer, contract near Dallas, TX",
        "ETL Developer, remote contract",
        "ETL Developer, contract near Dallas, TX",
    ]
    remote, metro = pack[0].filters, pack[1].filters
    assert remote.employment_type == ["contract", "contract_to_hire"]
    assert (remote.q, remote.workplace, remote.location) == ("Data Engineer", ["remote"], None)
    assert (metro.q, metro.workplace, metro.location) == ("Data Engineer", [], "Dallas, TX")
    assert not any(s.notify or s.fast_lane for s in pack)


def test_no_titles_means_no_pack_and_no_place_means_remote_only() -> None:
    assert starter_searches(Preferences(places=["Dallas, TX"])) == []
    assert [s.name for s in starter_searches(Preferences(titles=["Data Engineer"]))] == [
        "Data Engineer, remote contract"
    ]


def test_the_pack_is_capped_at_six_searches() -> None:
    prefs = Preferences(titles=[f"Title {n}" for n in range(10)], places=["Dallas, TX"])
    assert len(starter_searches(prefs)) == 6


def _person(client: TestClient, prefs: dict[str, object]) -> None:
    profile_id = client.post("/api/v1/profiles", json={"name": "Data roles"}).json()["id"]
    assert client.put(f"/api/v1/profiles/{profile_id}/preferences", json=prefs).status_code == 200


def test_finishing_the_welcome_saves_the_pack_once_and_it_is_editable(world: World) -> None:
    with signed_in_client(f"pack-{uuid7().hex[-10:]}@example.com") as client:
        _person(client, {"titles": ["Data Engineer"], "places": ["Dallas, TX"]})
        assert client.patch(ONBOARDING, json={"done": ["titles"]}).status_code == 200
        assert client.get(SAVED).json() == []  # not before the last step
        assert client.patch(ONBOARDING, json={"done": ["matches"]}).status_code == 200
        saved = client.get(SAVED).json()
        assert len(saved) == 2
        gone = client.delete(f"{SAVED}/{saved[0]['id']}")
        assert gone.status_code == 204
        client.patch(ONBOARDING, json={"done": ["matches"]})  # again: nothing comes back
        assert len(client.get(SAVED).json()) == 1


def test_a_person_with_saved_searches_or_no_titles_gets_no_pack(world: World) -> None:
    with signed_in_client(f"pack-a-{uuid7().hex[-8:]}@example.com") as own:
        _person(own, {"titles": ["Data Engineer"]})
        mine = {"name": "Mine", "filters": {"q": "spark"}}
        assert own.post(SAVED, json=mine).status_code == 201
        own.patch(ONBOARDING, json={"done": ["matches"]})
        assert [s["name"] for s in own.get(SAVED).json()] == ["Mine"]
    with signed_in_client(f"pack-b-{uuid7().hex[-8:]}@example.com") as bare:
        bare.patch(ONBOARDING, json={"done": ["matches"]})
        assert bare.get(SAVED).json() == []


def test_a_long_title_and_place_give_names_within_the_limit() -> None:
    prefs = Preferences(
        titles=["Senior Data Engineer / Big Data Engineer (Contract, C2C)"],
        places=["San Francisco Bay Area, California"],
    )
    names = [s.name for s in starter_searches(prefs)]
    assert len(names) == 2
    assert all(len(n) <= 100 for n in names)
    assert names[0] == "Senior Data Engineer / Big Data Engineer (Contract, C2C), remote contract"
    assert names[1].endswith(", contract near San Francisco Bay Area, California")


def test_a_pack_that_cannot_be_saved_never_fails_the_welcome(
    world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def broken(*args: object) -> None:
        raise RuntimeError("boom")

    monkeypatch.setattr("careeros_api.jobs.saved.starter.save_starter_pack", broken)
    with signed_in_client(f"pack-c-{uuid7().hex[-8:]}@example.com") as client:
        assert client.patch(ONBOARDING, json={"done": ["matches"]}).status_code == 200


def test_two_welcome_finishes_at_once_make_one_pack(world: World) -> None:
    import asyncio
    from uuid import UUID

    from careeros_api.identity import Principal
    from careeros_api.jobs.saved.starter import save_starter_pack

    with signed_in_client(f"pack-d-{uuid7().hex[-8:]}@example.com") as client:
        _person(client, {"titles": ["Data Engineer"]})
        state = client.app.state  # type: ignore[attr-defined]
        me = client.get("/api/v1/me").json()
        who = Principal(UUID(me["id"]), UUID(me["workspace_id"]), b"")

        async def three_at_once() -> None:
            await asyncio.gather(*(save_starter_pack(state.pool, state.kek, who) for _ in range(3)))

        assert client.portal is not None
        client.portal.call(three_at_once)
        assert len(client.get(SAVED).json()) == 1


def test_two_very_long_titles_keep_their_endings_and_differ() -> None:
    prefs = Preferences(titles=["Principal Cloud Data Platform Engineer " * 2], places=["Austin"])
    names = [s.name for s in starter_searches(prefs)]
    assert names[0].endswith(", remote contract")
    assert names[1].endswith(", contract near Austin")
    assert names[0] != names[1]
    assert all(len(n) <= 100 for n in names)
