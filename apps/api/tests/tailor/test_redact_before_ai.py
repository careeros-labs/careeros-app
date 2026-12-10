"""Redact before AI (CO-MAIL-13): a secret in the resume or the job posting never reaches the model.
The model is a fake that keeps every call; 078-05-1120 is the famous sample SSN."""

from typing import Any

import pytest

from careeros_api.tailor.ai import Call
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.tailor import test_cover_letter as letters
from tests.tailor import test_tailoring as tailoring

pytestmark = pytest.mark.anyio

SSN = "078-05-1120"
JOB = f"Airflow and SQL. Send your SSN {SSN} to apply."


def secret_line(resume: tuple[str, ...]) -> tuple[str, ...]:
    """Line 5, which the fake model cites, also holds the SSN."""
    return (*resume[:4], f"{resume[4]} (SSN {SSN})", *resume[5:])


def never_sent(calls: list[Call]) -> None:
    assert calls
    for call in calls:
        assert SSN not in call.prompt
        assert SSN not in call.system
        assert "[SSN]" in call.prompt


async def test_co_mail_13_tailoring_draft_and_check_never_see_the_ssn(
    pools: Any, world: World
) -> None:
    model = tailoring.fake(tailoring.GOOD)
    with signed_in_client("ravi@example.com", **tailoring.KEY) as client:
        task, _ = await tailoring.tailor(
            client, pools, model, job_text=JOB, resume=secret_line(tailoring.RESUME)
        )
    assert task["state"] == "succeeded", task
    assert [c.think for c in model.calls] == [True, False]  # draft, then check
    never_sent(model.calls)


async def test_co_mail_13_cover_letter_draft_shorter_and_check_never_see_the_ssn(
    pools: Any, world: World
) -> None:
    model = letters.FakeModel([letters.LONG, letters.GOOD])
    ingest_pool, app_pool, queue_pool = pools
    with signed_in_client("ravi@example.com", **tailoring.KEY) as client:
        s = await tailoring.setup(client, ingest_pool, JOB, secret_line(letters.RESUME))
        started = letters.start(client, s)
        assert started.status_code == 202, started.text
        await tailoring.work(app_pool, queue_pool, model)
        task = client.get(f"/api/v1/tasks/{started.json()['task_id']}").json()
    assert task["state"] == "succeeded", task
    assert [c.think for c in model.calls] == [True, True, False]  # draft, shorter, check
    never_sent(model.calls)
