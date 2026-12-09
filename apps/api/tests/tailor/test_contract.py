"""The tailoring contract: what is checked before any work starts."""

from uuid import uuid7

from pydantic import SecretStr

from tests.conftest import World
from tests.support.client import signed_in_client


def test_co_tlr_01_tailoring_checks_the_request_first(world: World) -> None:
    with signed_in_client("ravi@example.com", anthropic_api_key=SecretStr("not-real")) as client:
        no_key = client.post(f"/api/v1/jobs/{uuid7()}/tailor", json={"resume_id": str(uuid7())})
        wild = client.post(
            f"/api/v1/jobs/{uuid7()}/tailor",
            json={"resume_id": str(uuid7()), "strength": "aggressive"},
            headers={"Idempotency-Key": str(uuid7())},
        )
        unknown_job = client.post(
            f"/api/v1/jobs/{uuid7()}/tailor",
            json={"resume_id": str(uuid7())},
            headers={"Idempotency-Key": str(uuid7())},
        )
        document = client.get(f"/api/v1/documents/{uuid7()}")
        task = client.get(f"/api/v1/tasks/{uuid7()}")
        letter = client.post(  # an unknown job, like unknown_job above
            f"/api/v1/jobs/{uuid7()}/cover-letter",
            json={"resume_id": str(uuid7())},
            headers={"Idempotency-Key": str(uuid7())},
        )
    assert no_key.json()["error"]["code"] == "idempotency_key_required"
    assert wild.status_code == 422  # there is no level that allows invention
    assert (unknown_job.status_code, unknown_job.json()["error"]["code"]) == (404, "not_found")
    assert [document.status_code, task.status_code] == [404, 404]
    assert (letter.status_code, letter.json()["error"]["code"]) == (404, "not_found")
