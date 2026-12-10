"""L6 bridge work: short paid work while you look, only when every gate passes: a short-term job
type, no warning signs, the work types, workplace, places and pay you chose, and a work status
that clearly fits. Unknown never passes. Fictional people and jobs."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.bridge_work.service import check
from careeros_api.jobs import repo
from careeros_api.jobs.facts import to_facts
from careeros_api.jobs.schemas import RawJob
from careeros_api.jobs.service import job_card
from careeros_api.main import create_app
from careeros_api.platform.db import scoped_tx
from careeros_api.platform.mail import MemoryMailer
from careeros_api.settings import Settings
from tests.conftest import DATA_KEY, World, as_role
from tests.mail.test_reply_drafts import save_preferences
from tests.support.client import signed_in_client

URL = "/api/v1/bridge-work"
W2 = {
    "title": "Python Developer (W2 contract)",
    "text": "W2 only. 6 month contract. Remote, US.",
    "workplace": "remote",
}


def raw(n: str, title: str, text: str, **fields: Any) -> RawJob:
    return RawJob(
        source_job_id=n, title=title, url=f"https://jobs.example.com/{n}", text=text, **fields
    )


def verdict(prefs: dict[str, Any] | None, **job: Any) -> tuple[bool, str]:
    facts = to_facts(raw("1", **job))
    row = {
        "id": uuid7(),
        "title": job["title"],
        "company_id": None,
        "facts": facts,
        "posted_at": None,
        "first_seen_at": datetime.now(UTC),
        "status": "active",
        "apply_url": None,
        "requisition_id": None,
        "raw_text": job["text"],
    }
    return check(job_card(row, None, prefs), prefs)


def test_l6_every_gate() -> None:
    prefs: dict[str, Any] = {}
    assert verdict(prefs, **W2) == (
        False,
        "Set your work status first; CareerOS does not guess it.",
    )
    prefs["work_status"] = "green_card"
    ok, why = verdict(prefs, **W2)
    assert ok
    assert (
        why == "Contract, remote. Your work status (Green card) fits this job's terms: W2 contract."
    )
    full_time = {"title": "Engineer", "text": "Full-time role.", "workplace": "remote"}
    assert verdict(prefs, **full_time) == (
        False,
        "The posting does not say it is contract, temporary or part-time work.",
    )
    assert verdict(prefs | {"employment_types": ["full_time"]}, **W2) == (
        False,
        "Not a work type you chose.",
    )
    assert verdict(prefs | {"tax_terms": ["c2c"]}, **W2) == (False, "Not a work type you chose.")
    chosen = prefs | {
        "employment_types": ["contract"],
        "tax_terms": ["w2", "c2c"],
        "workplace": "remote_only",
    }
    assert verdict(chosen, **W2)[0]
    onsite = W2 | {"text": "W2 only. 6 month contract. Onsite in Dallas, TX.", "workplace": None}
    assert verdict(chosen, **onsite) == (
        False,
        "You chose remote only, and this job is not clearly remote.",
    )
    # A W2 contract is only "check" for STEM OPT: not bridge work.
    assert not verdict(prefs | {"work_status": "stem_opt"}, **W2)[0]


def test_l6_places_you_chose() -> None:
    prefs = {"work_status": "citizen", "places": ["Austin"]}
    dallas = W2 | {"workplace": "onsite", "locations": ("Dallas, TX",)}
    assert verdict(prefs, **dallas) == (False, "Not in a place you chose.")
    assert verdict(prefs, **dallas | {"locations": ("Austin, TX",)})[0]
    assert verdict(prefs, **dallas | {"workplace": None, "locations": ()})[0] is False
    assert verdict(prefs, **W2)[0]  # remote work is fine wherever you live


@pytest.mark.parametrize(
    ("places", "location", "shown"),
    [
        (["NY", "LA"], "Sunnyvale, CA", False),  # "ny" inside a word is not New York
        (["NY", "LA"], "Atlanta, GA", False),  # "la" inside a word is not Los Angeles
        (["Los Angeles"], "Los Angeles, CA", True),  # a place of several words
        (["LA"], "Los Angeles, CA", False),  # no table of city short forms exists yet
        (["ny"], "New York, NY", True),  # a state code as a whole word, any capitals
        (["Austin"], "Austin/Remote-friendly, TX", True),  # slashes split places too
    ],
)
def test_l6_places_match_whole_words(places: list[str], location: str, shown: bool) -> None:
    job = W2 | {"workplace": "onsite", "locations": (location,)}
    assert verdict({"work_status": "citizen", "places": places}, **job)[0] is shown


def test_l6_pay_under_your_minimum() -> None:
    floor = {"tax_term": "w2", "amount": "60", "currency": "USD", "period": "hour"}
    prefs = {"work_status": "citizen", "rate_floors": [floor]}
    low = W2 | {"text": "W2 only. 6 month contract. $40/hr."}
    ok, why = verdict(prefs, **low)
    assert (ok, why) == (False, "Pays up to 40; your W2 floor is 60 per hour.")
    assert verdict(prefs, **W2 | {"text": "W2 only. 6 month contract. $75/hr."})[0]
    assert verdict(prefs, **W2)[0]  # pay not stated: not a reason to hide it


def test_l6_a_warning_sign_never_shows() -> None:
    scam = W2 | {"text": "W2 only. 6 month contract. Pay a small fee for training first."}
    ok, why = verdict({"work_status": "citizen"}, **scam)
    assert not ok
    assert why.startswith("Warning sign: Asks you to pay a fee")


@pytest.mark.parametrize(
    ("status", "text", "said"),
    [
        ("green_card", "W2 only. 6 month contract. US citizens only.", "limits hiring to US"),
        ("opt", "W2 only. 6 month contract. No visa sponsorship.", "may not sponsor"),
        ("green_card", "W2 only. 6 month contract. Secret clearance required.", "clearance"),
        ("h1b", "1099 contract, 6 months.", "1099"),
    ],
)
def test_l6_a_job_that_needs_what_you_do_not_have_never_shows(
    status: str, text: str, said: str
) -> None:
    ok, why = verdict({"work_status": status}, **W2 | {"title": "Python Developer", "text": text})
    assert not ok
    assert said in why


def test_l6_contract_terms_alone_count_as_short_term() -> None:
    ok, why = verdict(
        {"work_status": "citizen"},
        title="Data Engineer",
        text="C2C or 1099 welcome. Remote.",
        workplace="remote",
    )
    assert (ok, why.split(".")[0]) == (True, "1099, C2C, remote")


async def post_jobs(ingest_pool: AsyncConnectionPool, marker: str, jobs: list[RawJob]) -> None:
    now = datetime.now(UTC)
    async with scoped_tx(ingest_pool, user_id=None, workspace_id=None) as conn:
        company = await repo.ensure_company(conn, f"Example Bank {marker}")
        cur = await conn.execute(
            "INSERT INTO boards (company_id, reader, url, host)"
            " VALUES (%s, 'lever', %s, 'x') RETURNING id",
            (company, f"https://jobs.lever.co/{marker}"),
        )
        board = await cur.fetchone()
        assert board is not None
        await repo.upsert_postings(conn, (board[0], company, f"lever-{marker}"), jobs, now)


def mine(client: TestClient, marker: str) -> list[dict[str, Any]]:
    answer = client.get(URL)
    assert answer.status_code == 200, answer.text
    items: list[dict[str, Any]] = answer.json()["items"]
    return [item for item in items if marker in item["job"]["title"]]


@pytest.mark.anyio
async def test_l6_lists_only_passing_jobs_newest_first(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = f"zq{uuid7().hex[-10:]}"
    now = datetime.now(UTC)
    await post_jobs(
        ingest_pool,
        marker,
        [
            raw(
                f"{marker}-old",
                f"Python Developer {marker} old",
                W2["text"],
                workplace="remote",
                posted_at=now - timedelta(days=5),
            ),
            raw(
                f"{marker}-new",
                f"Python Developer {marker} new",
                W2["text"],
                workplace="remote",
                posted_at=now - timedelta(days=1),
            ),
            raw(
                f"{marker}-ft",
                f"Staff Engineer {marker} ft",
                "Full-time role with benefits.",
                workplace="remote",
                posted_at=now,
            ),
            raw(
                f"{marker}-fee",
                f"Python Developer {marker} fee",
                f"{W2['text']} Pay a small fee for training first.",
                workplace="remote",
                posted_at=now,
            ),
        ],
    )
    with signed_in_client(f"bridge-{uuid7().hex[-10:]}@example.com") as client:
        save_preferences(client, workplace="remote_only")
        before = client.get(URL).json()
        save_preferences(
            client, workplace="remote_only", work_status="green_card", work_status_consent=True
        )
        shown = mine(client, marker)
        body = client.get(URL).json()
    assert (before["items"], before["work_status_set"]) == ([], False)
    assert body["work_status_set"] is True
    assert "not legal advice" in body["note"]
    assert [item["job"]["title"].split()[-1] for item in shown] == ["new", "old"]
    assert shown[0]["why"].startswith("Contract, remote.")
    assert len(body["items"]) <= 50


def test_l6_another_workspace_never_sees_my_private_job(world: World) -> None:
    marker = f"zq{uuid7().hex[-8:]}"
    post = f"Role: Python Developer {marker}\nRemote\nRate: $65/hr C2C\nDuration: 12 months\n"
    # Fresh people: the shared Ravi and Meera keep the preferences other test files expect.
    with signed_in_client(f"ravi-{marker}@example.com") as ravi:
        save_preferences(ravi, work_status="citizen", work_status_consent=True)
        assert ravi.post("/api/v1/pasted-jobs", json={"text": post, "from": "telegram"}).is_success
        seen_by_ravi = mine(ravi, marker)
    with signed_in_client(f"meera-{marker}@example.com") as meera:
        save_preferences(meera, work_status="citizen", work_status_consent=True)
        seen_by_meera = mine(meera, marker)
    assert len(seen_by_ravi) == 1
    assert seen_by_meera == []


def test_l6_not_signed_in_is_401(world: World) -> None:
    settings = Settings(env="dev", database_url=as_role("careeros_app"), data_key=DATA_KEY)
    with TestClient(create_app(settings, MemoryMailer()), base_url="https://testserver") as client:
        response = client.get(URL)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthenticated"
