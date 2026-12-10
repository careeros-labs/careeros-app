"""The Careful review queue over the API: each prepared run shows the resume it would use and the
usual form answers with where each comes from (your profile, or left for you: never AI), and
says that nothing happens if you do nothing. A run you skipped can be put back (Undo); a run
autopilot skipped for your safety cannot. Fictional people and companies only."""

from typing import Any
from uuid import uuid7

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.autopilot.service import REVIEW_QUESTIONS
from careeros_api.profile.answers import classify
from tests.autopilot.test_runs import GOOD, RUNS, careful, fresh_email, post_jobs, prepare, wants
from tests.profile.test_legal_reconfirm import age
from tests.support.client import signed_in_client
from tests.support.files import pdf_with_lines

pytestmark = pytest.mark.anyio


def review(client: TestClient, run: dict[str, Any]) -> Any:
    return client.get(f"{RUNS}/{run['id']}/review")


def skip(client: TestClient, run: dict[str, Any], version: int = 1) -> Any:
    return client.patch(
        f"{RUNS}/{run['id']}",
        json={"state": "skipped", "reason": "Pay too low"},
        headers={"If-Match": f'"{version}"'},
    )


def undo(client: TestClient, run: dict[str, Any], version: int) -> Any:
    return client.post(f"{RUNS}/{run['id']}/undo-skip", headers={"If-Match": f'"{version}"'})


def test_co_ans_01_each_review_question_is_read_as_its_own_saved_answer() -> None:
    assert {key: classify(text) for key, text in REVIEW_QUESTIONS.items()} == {
        key: key for key in REVIEW_QUESTIONS
    }


def test_co_app_04_review_and_undo_need_sign_in(admin_db: str) -> None:
    with signed_in_client(fresh_email()) as client:
        client.cookies.clear()
        looked = client.get(f"{RUNS}/{uuid7()}/review")
        undone = client.post(f"{RUNS}/{uuid7()}/undo-skip", headers={"If-Match": '"1"'})
    assert (looked.status_code, undone.status_code) == (401, 401)


async def test_co_app_12_review_shows_the_resume_and_each_answers_source_never_ai(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        profile = client.get("/api/v1/profiles").json()[0]
        base = f"/api/v1/profiles/{profile['id']}/answers"
        assert client.put(f"{base}/desired_rate", json={"answer": "$80/hr C2C"}).status_code == 200
        legal = {"answer": True, "consent": True}
        assert client.put(f"{base}/authorized_to_work", json=legal).status_code == 200
        resume = client.post(
            "/api/v1/resumes",
            files={"file": ("lina.pdf", pdf_with_lines("Lina Example", "Spark"), "x")},
        )
        assert resume.status_code == 201, resume.text
        careful(client)
        (run,) = prepare(client)["items"]
        shown = review(client, run)
    assert shown.status_code == 200, shown.text
    body = shown.json()
    assert body["run"]["id"] == run["id"]
    assert body["if_ignored"] == "If you do nothing, we will not apply."
    assert body["resume"] == {
        "kind": "newest_upload",
        "id": resume.json()["id"],
        "name": "lina.pdf",
    }
    answers = {a["key"]: a for a in body["answers"]}
    assert (answers["desired_rate"]["answer"], answers["desired_rate"]["source"]) == (
        "$80/hr C2C",
        "profile",
    )
    assert answers["authorized_to_work"]["source"] == "profile"
    assert answers["authorized_to_work"]["answer"] == "Yes"
    assert answers["authorized_to_work"]["legal"] is True
    # Not saved: left for the person, never filled by AI, legal or not.
    assert (answers["sponsorship"]["answer"], answers["sponsorship"]["source"]) == (
        None,
        "needs_you",
    )
    assert answers["sponsorship"]["legal"] is True
    assert {a["source"] for a in body["answers"]} <= {"profile", "needs_you"}
    assert all(a["label"] for a in body["answers"])


async def test_co_app_12_without_a_resume_the_review_says_so(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client)
        (run,) = prepare(client)["items"]
        body = review(client, run).json()
    assert body["resume"] is None


async def test_co_app_07_a_skip_you_made_can_be_undone_once(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD, "two": GOOD})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client)
        one, two = prepare(client)["items"]
        skipped = skip(client, one)
        stale = undo(client, one, 1)
        back = undo(client, one, 2)
        twice = undo(client, one, 3)
        done = client.patch(
            f"{RUNS}/{two['id']}", json={"state": "submitted"}, headers={"If-Match": '"1"'}
        )
        applied = undo(client, two, 2)
    assert (one["undoable"], skipped.json()["state"], skipped.json()["undoable"]) == (
        False,
        "skipped",
        True,
    )
    assert stale.status_code == 409
    assert back.status_code == 200, back.text
    assert back.json()["state"] == one["state"]
    assert back.json()["version"] == 3
    assert back.json()["undoable"] is False
    assert back.headers["ETag"] == '"3"'
    assert back.json()["reason"] == one["reason"]
    assert twice.status_code == 409
    assert done.status_code == 200
    assert applied.status_code == 409
    assert applied.json()["error"]["code"] == "run_closed"


async def test_co_app_12_a_safety_skip_can_never_be_undone(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    scam = f"{GOOD} You must pay a fee of $50 for the starter kit."
    await post_jobs(ingest_pool, marker, "Example Bank", {"scam": scam})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client)
        (run,) = prepare(client)["items"]
        tried = undo(client, run, 1)
    assert (run["state"], run["undoable"]) == ("skipped", False)
    assert tried.status_code == 409
    assert tried.json()["error"]["code"] == "run_closed"


async def test_h7_another_person_never_reviews_or_undoes_your_run(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD})
    # Fresh people: a profile made here must not become a shared test person's default.
    with signed_in_client(fresh_email()) as ravi:
        wants(ravi, marker)
        careful(ravi)
        (run,) = prepare(ravi)["items"]
        assert skip(ravi, run).status_code == 200
    with signed_in_client(fresh_email()) as meera:
        looked = review(meera, run)
        undone = undo(meera, run, 2)
    assert (looked.status_code, undone.status_code) == (404, 404)


async def test_co_app_07_undo_gives_back_the_runs_own_reason(
    ingest_pool: AsyncConnectionPool,
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    legal = f"{GOOD} Active Secret clearance required."
    await post_jobs(ingest_pool, marker, "Example Bank", {"legal": legal})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client)
        (run,) = prepare(client)["items"]
        skip(client, run)
        back = undo(client, run, 2)
    assert run["state"] == "needs_you"
    assert (back.json()["state"], back.json()["reason"]) == ("needs_you", run["reason"])


async def test_co_ans_09_review_says_which_legal_answer_waits_for_still_true(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        [profile] = client.get("/api/v1/profiles").json()
        legal = {"answer": True, "consent": True}
        base = f"/api/v1/profiles/{profile['id']}/answers"
        assert client.put(f"{base}/authorized_to_work", json=legal).status_code == 200
        careful(client)
        (run,) = prepare(client)["items"]
        age(admin_db, profile["id"], 91)
        body = review(client, run).json()
    answers = {a["key"]: a for a in body["answers"]}
    assert answers["authorized_to_work"] == answers["authorized_to_work"] | {
        "answer": None,
        "source": "needs_you",
        "needs_reconfirm": True,
    }
    assert answers["sponsorship"]["needs_reconfirm"] is False


async def test_co_app_07_a_failed_run_can_be_skipped_and_put_back(
    ingest_pool: AsyncConnectionPool, admin_db: str
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    await post_jobs(ingest_pool, marker, "Example Bank", {"one": GOOD})
    with signed_in_client(fresh_email()) as client:
        wants(client, marker)
        careful(client)
        (run,) = prepare(client)["items"]
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute(
                "UPDATE autopilot_runs SET state = 'failed', reason = 'The form did not load.'"
                " WHERE id = %s",
                (run["id"],),
            )
        skipped = skip(client, run)
        back = undo(client, run, 2)
    assert skipped.status_code == 200, skipped.text
    assert (back.json()["state"], back.json()["reason"]) == ("failed", "The form did not load.")
