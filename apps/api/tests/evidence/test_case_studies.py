"""H12 case studies (book: data.md L260 "built from verified evidence only"; CO-PORT-01: problem,
approach, what I built, result, what I learned; editable). Sealed per person."""

from uuid import uuid7

import psycopg

from tests.conftest import World
from tests.support.client import signed_in_client

URL = "/api/v1/case-studies"
STORY = {
    "situation": "Nightly loads took 6 hours.",
    "action": "Rewrote the joins in Spark and partitioned by day.",
    "result": "Loads finish in 40 minutes.",
    "metrics": [{"value": "6 h to 40 min", "what": "nightly load time"}],
    "skills": ["Spark", "SQL"],
    "where": "Example Bank",
}


def fresh_email() -> str:
    return f"case-{uuid7().hex[-10:]}@example.com"


def test_h12_a_case_study_is_filled_from_confirmed_stories_and_sealed(
    world: World, admin_db: str
) -> None:
    with signed_in_client(fresh_email()) as client:
        story = client.post("/api/v1/evidence", json=STORY).json()
        made = client.post(
            URL, json={"title": "Faster nightly loads", "evidence_ids": [story["id"]]}
        )
        listed = client.get(URL).json()["items"]
    assert made.status_code == 201, made.text
    study = made.json()
    assert study["problem"] == "Nightly loads took 6 hours."
    assert study["built"] == "Rewrote the joins in Spark and partitioned by day."
    assert study["result"] == "Loads finish in 40 minutes. (6 h to 40 min: nightly load time)"
    assert study["skills"] == ["Spark", "SQL"]
    assert [s["id"] for s in listed] == [study["id"]]
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute(
            "SELECT body_enc FROM case_studies WHERE id = %s", (study["id"],)
        ).fetchone()
    assert row is not None
    assert b"Nightly" not in bytes(row[0])


def test_h12_only_your_confirmed_stories_can_back_a_case_study(world: World, admin_db: str) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        ravis = ravi.post("/api/v1/evidence", json=STORY).json()
    with signed_in_client(fresh_email()) as client:
        mine = client.post("/api/v1/evidence", json=STORY).json()
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("UPDATE evidence SET verified = false WHERE id = %s", (mine["id"],))
        draft = client.post(URL, json={"title": "From a draft", "evidence_ids": [mine["id"]]})
        other = client.post(URL, json={"title": "From Ravi", "evidence_ids": [ravis["id"]]})
        none = client.post(URL, json={"title": "From nothing", "evidence_ids": []})
    assert (draft.status_code, other.status_code, none.status_code) == (422, 422, 422)
    assert draft.json()["error"]["code"] == "evidence_not_confirmed"


def test_h12_edit_with_version_and_delete(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        story = client.post("/api/v1/evidence", json=STORY).json()
        made = client.post(URL, json={"title": "Loads", "evidence_ids": [story["id"]]}).json()
        edited = client.patch(
            f"{URL}/{made['id']}",
            json={"learned": "Partition first, then tune joins."},
            headers={"If-Match": f'"{made["version"]}"'},
        )
        stale = client.patch(
            f"{URL}/{made['id']}", json={"title": "x"}, headers={"If-Match": f'"{made["version"]}"'}
        )
        gone = client.delete(f"{URL}/{made['id']}")
        after = client.get(URL).json()["items"]
    assert edited.status_code == 200, edited.text
    assert edited.json()["learned"] == "Partition first, then tune joins."
    assert edited.json()["problem"] == "Nightly loads took 6 hours."
    assert stale.status_code == 409
    assert gone.status_code == 204
    assert after == []


def test_h12_another_person_cannot_see_or_change_a_case_study(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        story = ravi.post("/api/v1/evidence", json=STORY).json()
        made = ravi.post(URL, json={"title": "Loads", "evidence_ids": [story["id"]]}).json()
    with signed_in_client("meera@example.com") as meera:
        listed = [s["id"] for s in meera.get(URL).json()["items"]]
        changed = meera.patch(f"{URL}/{made['id']}", json={"title": "x"})
    assert made["id"] not in listed
    assert changed.status_code == 404


def test_h12_a_case_study_says_when_a_story_it_was_built_from_is_gone(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        kept = client.post("/api/v1/evidence", json=STORY).json()
        gone = client.post(
            "/api/v1/evidence", json={**STORY, "action": "Tuned Spark memory."}
        ).json()
        made = client.post(
            URL, json={"title": "Loads", "evidence_ids": [kept["id"], gone["id"]]}
        ).json()
        client.delete(f"/api/v1/evidence/{gone['id']}")
        listed = client.get(URL).json()["items"]
    assert made["sources_missing"] == 0
    assert listed[0]["sources_missing"] == 1


def test_h12_an_edit_answer_also_says_a_story_is_gone(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        kept = client.post("/api/v1/evidence", json=STORY).json()
        gone = client.post(
            "/api/v1/evidence", json={**STORY, "action": "Tuned Spark memory."}
        ).json()
        made = client.post(
            URL, json={"title": "Loads", "evidence_ids": [kept["id"], gone["id"]]}
        ).json()
        client.delete(f"/api/v1/evidence/{gone['id']}")
        edited = client.patch(f"{URL}/{made['id']}", json={"learned": "Partition first."})
    assert edited.status_code == 200, edited.text
    assert edited.json()["sources_missing"] == 1
