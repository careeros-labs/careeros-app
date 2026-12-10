"""CO-EVAL-06: the person can say "learn later" or "not for me" about a gap (kept in the
append-only action log), and see the must-haves most of their own jobs ask for that they cannot
prove yet. Only their own jobs and choices; never anyone else's."""

from fastapi.testclient import TestClient

from tests.conftest import World
from tests.jobs.test_capture import new_marker
from tests.roles.test_rubrics import job_with
from tests.support.client import signed_in_client
from tests.today.test_today import fresh_email

ACTIONS = "/api/v1/jobs/{}/gaps/actions"


def saved_job(client: TestClient, text: str) -> str:
    job_id = job_with(client, new_marker(), text)
    made = client.post("/api/v1/applications", json={"job_id": job_id})
    assert made.status_code == 201, made.text
    return job_id


def act(client: TestClient, job_id: str, name: str, action: str) -> int:
    return client.post(ACTIONS.format(job_id), json={"name": name, "action": action}).status_code


def test_f3_a_gap_choice_is_kept_and_the_newest_one_counts(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        job = saved_job(client, "Kafka is required.")
        assert act(client, job, "Kafka", "learn_later") == 201
        first = client.get(ACTIONS.format(job)).json()["items"]
        assert act(client, job, "Kafka", "not_for_me") == 201
        later = client.get(ACTIONS.format(job)).json()["items"]
    assert [(a["name"], a["action"]) for a in first] == [("Kafka", "learn_later")]
    assert [(a["name"], a["action"]) for a in later] == [("Kafka", "not_for_me")]


def test_h7_gap_choices_stay_with_their_person(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        job = saved_job(client, "Kafka is required.")
        act(client, job, "Kafka", "learn_later")
    with signed_in_client(fresh_email()) as other:
        # A captured job is private: another person cannot see it or act on it.
        assert other.get(ACTIONS.format(job)).status_code == 404
        assert act(other, job, "Kafka", "learn_later") == 404


def test_f3_only_the_two_choices_are_accepted(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        job = saved_job(client, "Kafka is required.")
        assert act(client, job, "Kafka", "add_skill") == 422
        assert act(client, job, "", "learn_later") == 422


def test_f3_top_gaps_count_missing_must_haves_across_your_jobs(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        both = saved_job(client, "Kafka is required.\nSpark is required.")
        saved_job(client, "Kafka is required.")
        saved_job(client, "Airflow is a plus.")
        top = client.get("/api/v1/gaps/top").json()
        act(client, both, "Spark", "not_for_me")
        after = client.get("/api/v1/gaps/top").json()
    assert top["jobs_checked"] == 3
    assert [(g["name"], g["jobs"]) for g in top["items"]] == [("Kafka", 2), ("Spark", 1)]
    # A gap the person said is not for them is not pushed at them again.
    assert [g["name"] for g in after["items"]] == ["Kafka"]
