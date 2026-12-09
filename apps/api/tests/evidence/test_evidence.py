"""H12 evidence bank (book: work/resume.md "one evidence bank, many honest versions"; requirements
CO-EVD-01/02/03/05): the person's own true stories about their work, sealed with their key. Typed
items are the person's own words; imported ones are drafts until the person confirms each.
Each skill shows a proof level: proven / mentioned / none."""

from uuid import uuid7

import psycopg

from tests.conftest import World
from tests.support.client import signed_in_client

URL = "/api/v1/evidence"


def fresh_email() -> str:
    return f"evidence-{uuid7().hex[-10:]}@example.com"


STORY = {
    "situation": "Nightly loads took 6 hours.",
    "action": "Rewrote the joins in Spark and partitioned by day.",
    "result": "Loads finish in 40 minutes.",
    "metrics": [{"value": "6 h to 40 min", "what": "nightly load time"}],
    "tools": [{"tool": "Spark", "how_used": "partitioned joins"}],
    "skills": ["Spark", "SQL"],
    "where": "Example Bank",
}


def with_skills(client, skills: list[str]) -> None:  # type: ignore[no-untyped-def]
    profile = client.post("/api/v1/profiles", json={"name": "Main"}).json()
    saved = client.put(f"/api/v1/profiles/{profile['id']}/preferences", json={"skills": skills})
    assert saved.status_code == 200, saved.text


def test_h12_a_typed_story_is_kept_confirmed_and_sealed(world: World, admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        made = client.post(URL, json=STORY)
        listed = client.get(URL).json()
    assert made.status_code == 201, made.text
    item = made.json()
    assert (item["origin"], item["verified"]) == ("typed", True)
    assert item["action"] == STORY["action"]
    assert [i["id"] for i in listed["items"]] == [item["id"]]
    with psycopg.connect(admin_db, autocommit=True) as conn:
        row = conn.execute("SELECT body_enc FROM evidence WHERE id = %s", (item["id"],)).fetchone()
    assert row is not None
    assert b"partitioned" not in bytes(row[0])


def test_h12_proof_level_per_skill_is_proven_mentioned_or_none(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        with_skills(client, ["Spark", "Kafka", "Python"])
        client.post(URL, json=STORY)
        proof = {p["skill"]: p["level"] for p in client.get(URL).json()["proof"]}
    # Spark: a confirmed story uses it. Kafka/Python: only in the skills list. SQL: in the story.
    assert proof == {
        "Spark": "proven",
        "Kafka": "mentioned",
        "Python": "mentioned",
        "SQL": "proven",
    }


def test_h12_a_draft_proves_nothing_until_confirmed(world: World, admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        with_skills(client, ["Spark"])
        made = client.post(URL, json=STORY).json()
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("UPDATE evidence SET verified = false WHERE id = %s", (made["id"],))
        before = {p["skill"]: p["level"] for p in client.get(URL).json()["proof"]}
        confirmed = client.patch(
            f"{URL}/{made['id']}",
            json={"verified": True},
            headers={"If-Match": f'"{made["version"]}"'},
        )
        after = {p["skill"]: p["level"] for p in client.get(URL).json()["proof"]}
    assert before["Spark"] == "mentioned"
    assert confirmed.status_code == 200, confirmed.text
    assert after["Spark"] == "proven"


def test_h12_edit_with_version_and_delete(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        made = client.post(URL, json=STORY).json()
        edited = client.patch(
            f"{URL}/{made['id']}",
            json={"result": "Loads finish in 35 minutes."},
            headers={"If-Match": f'"{made["version"]}"'},
        )
        stale = client.patch(
            f"{URL}/{made['id']}",
            json={"result": "x"},
            headers={"If-Match": f'"{made["version"]}"'},
        )
        gone = client.delete(f"{URL}/{made['id']}")
        after = client.get(URL).json()["items"]
    assert edited.status_code == 200, edited.text
    assert edited.json()["result"] == "Loads finish in 35 minutes."
    assert stale.status_code == 409
    assert gone.status_code == 204
    assert after == []


def test_h12_numbers_and_sensitive_text_are_checked(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        empty = client.post(URL, json={"skills": ["Spark"]})
        ssn = client.post(URL, json={**STORY, "situation": "My SSN is 123-45-6789."})
    assert empty.status_code == 422  # a story needs at least what you did
    assert ssn.status_code == 422


def test_h12_another_person_cannot_see_or_change_it(world: World) -> None:
    with signed_in_client("ravi@example.com") as ravi:
        made = ravi.post(URL, json=STORY).json()
    with signed_in_client("meera@example.com") as meera:
        listed = [i["id"] for i in meera.get(URL).json()["items"]]
        changed = meera.patch(f"{URL}/{made['id']}", json={"result": "x"})
        deleted = meera.delete(f"{URL}/{made['id']}")
    assert made["id"] not in listed
    assert (changed.status_code, deleted.status_code) == (404, 404)


def test_h12_a_null_verified_never_turns_a_confirmed_item_back_into_a_draft(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        made = client.post(URL, json=STORY).json()
        edited = client.patch(f"{URL}/{made['id']}", json={"verified": None, "result": "Faster."})
    assert edited.status_code == 200, edited.text
    assert edited.json()["verified"] is True
