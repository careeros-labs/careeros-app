"""CO-INT-10: a pasted take-home task is read with the scam-shield rules before the person spends
time on it. It only warns; nothing is stored. Fictional text."""

from datetime import UTC, datetime, timedelta

import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.interviews.task_check import check
from tests.conftest import World
from tests.interviews.test_rounds import add, applications, at
from tests.support.client import signed_in_client
from tests.support.jobs import seed
from tests.support.timing import best_cpu_seconds
from tests.today.test_today import fresh_email

pytestmark = pytest.mark.anyio

CLEAN = "Build a small REST endpoint that returns the sum of two numbers. Plan about 2 hours."

SIGNS = {
    "asks_fee": "You must pay a registration fee of $50 to receive the task.",
    "equipment_cheque": "We will send a cheque so you can buy a laptop from our vendor.",
    "chat_app": "Send your answer to our hiring manager on Telegram.",
    "asks_ssn_or_bank": "Send your bank account details so we can set you up.",
    "crypto_or_gift_cards": "You will be paid in gift cards.",
    "long_unpaid_task": "This take-home assignment takes about 8 hours and is unpaid.",
    "asks_credentials": "Share your GitHub password so we can review the repo.",
    "asks_purchase_or_install": "Please buy a licence for our tool and install it first.",
    "personal_email": "Send the finished work to my personal email, jobs.test@gmail.com.",
    "production_work": "Fix the live bug in our production checkout, then ship the fix.",
    "file_download": "Download task.exe from this link and run it.",
    "huge_scope": "Build the complete platform with frontend, backend and admin. It takes 5 days.",
}


def codes(text: str) -> set[str]:
    return {s.code for s in check(text).signals}


@pytest.mark.parametrize("code", SIGNS)
def test_co_int_10_each_sign_is_found_with_its_own_words(code: str) -> None:
    out = check(SIGNS[code])
    found = {s.code: s for s in out.signals}
    assert code in found
    assert found[code].quote
    assert found[code].quote in SIGNS[code]
    assert out.verdict != "fine"


def test_co_int_10_a_clean_task_is_fine() -> None:
    out = check(CLEAN)
    assert (out.verdict, out.signals) == ("fine", [])


def test_co_int_10_a_scam_sign_is_careful_a_softer_one_is_check() -> None:
    assert check(SIGNS["asks_credentials"]).verdict == "careful"
    assert check(SIGNS["personal_email"]).verdict == "check"


@pytest.mark.parametrize(
    "text",
    [
        "Build a sign-up page. Hash your passwords with bcrypt.",
        "Build a small CLI that summarises articles. Use your own OpenAI API key; never commit it.",
        "Keep your API keys in environment variables, not in the code.",
        "The exercise mirrors our production stack.",
        "Give the password field a label.",
        "Enter the password twice to confirm.",
        "Send the reset password link by email.",
        "Provide credentials for the demo user you create.",
        "What is your password policy design?",
        "Payments are due monthly in the invoice app you build.",
    ],
)
def test_co_int_10_normal_tasks_stay_fine(text: str) -> None:
    assert check(text).verdict == "fine"


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Pay a $200 software license fee before starting.", "asks_fee"),
        ("Pay $99 for the test environment.", "asks_fee"),
        ("Share your bank login.", "asks_credentials"),
        ("Please share credentials for your AWS account.", "asks_credentials"),
        ("What is your bank password?", "asks_credentials"),
        ("Payment of $75 is required to unlock the test.", "asks_fee"),
    ],
)
def test_co_int_10_more_asks_are_flagged(text: str, code: str) -> None:
    out = check(text)
    assert code in {s.code for s in out.signals}
    assert [s.code for s in out.signals].count(code) == 1
    assert out.verdict == "careful"


def test_co_int_10_a_refused_sign_does_not_count() -> None:
    assert codes("This is not production work. We never ask for a password.") == set()


def test_co_int_10_hostile_text_is_fast() -> None:
    hostile = ("buy buy install download personal email password " * 4000)[:20000]
    assert best_cpu_seconds(lambda: check(hostile), limit=0.5) < 0.5


async def test_co_int_10_endpoint_checks_without_storing(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as client:
        made = add(
            client,
            applications(client, marker)[0]["id"],
            starts_at=at(datetime.now(UTC) + timedelta(days=3)),
        )
        url = f"/api/v1/rounds/{made['id']}/task-check"
        got = client.post(url, json={"text": SIGNS["chat_app"]})
        assert got.status_code == 200, got.text
        assert got.json()["verdict"] == "careful"
        assert got.json()["signals"][0]["quote"]
        assert client.post(url, json={"text": "   "}).status_code == 422
        assert client.get(f"/api/v1/rounds/{made['id']}").json() == made  # nothing stored


async def test_co_int_10_another_persons_round_is_404(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(fresh_email()) as one:
        made = add(
            one,
            applications(one, marker)[0]["id"],
            starts_at=at(datetime.now(UTC) + timedelta(days=3)),
        )
    with signed_in_client(fresh_email()) as two:
        got = two.post(f"/api/v1/rounds/{made['id']}/task-check", json={"text": CLEAN})
    assert got.status_code == 404
