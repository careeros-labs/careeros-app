"""J4b channel shares: measured per channel, a suggestion only, and changes only once approved."""

import random
from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.channels import plan
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

NOW = {"direct_employer": 40, "staffing_vendor": 25, "vendor_mail": 15, "referral": 15, "other": 5}


def test_j4b_the_channel_comes_from_the_job_never_a_new_column() -> None:
    assert plan.channel_of(vendor_mail=True, poster_kind="employer") == "vendor_mail"
    assert plan.channel_of(vendor_mail=False, poster_kind="staffing_agency") == "staffing_vendor"
    assert plan.channel_of(vendor_mail=False, poster_kind="prime_vendor") == "staffing_vendor"
    assert plan.channel_of(vendor_mail=False, poster_kind="employer") == "direct_employer"
    assert plan.channel_of(vendor_mail=False, poster_kind=None) == "other"


def test_j4b_too_few_applications_give_no_suggestion() -> None:
    counts = {"direct_employer": (5, 1), "staffing_vendor": (4, 4)}
    suggested, why = plan.suggest(NOW, counts)
    assert suggested is None
    assert why == ["Too few applications to compare channels (each needs 5 in the last 56 days)."]


def test_j4b_share_moves_toward_the_channel_that_answers_more_and_adds_up_to_100() -> None:
    # Direct: 1 answer of 10; staffing: 6 of 10. Smoothed rates 2/12 and 7/12 split their 65%.
    counts = {"direct_employer": (10, 1), "staffing_vendor": (10, 6)}
    suggested, why = plan.suggest(NOW, counts)
    assert suggested == {
        "direct_employer": 14,
        "staffing_vendor": 51,
        "vendor_mail": 15,
        "referral": 15,
        "other": 5,
    }
    assert sum(suggested.values()) == 100
    assert why == [
        "Direct employer: 1 answer from 10 applications",
        "Staffing vendor: 6 answers from 10 applications",
    ]


def test_j4b_a_channel_with_no_answers_keeps_the_floor() -> None:
    counts = {"direct_employer": (20, 0), "staffing_vendor": (20, 19)}
    suggested, _ = plan.suggest(NOW, counts)
    assert suggested is not None
    assert suggested["direct_employer"] >= 5
    assert sum(suggested.values()) == 100


# The API: measured per channel, the plan in force, approval with history.
URL = "/api/v1/insights/channels"
SPLIT = {"direct_employer": 30, "staffing_vendor": 40, "vendor_mail": 20, "referral": 5, "other": 5}


def fresh_email() -> str:
    return f"channels-{uuid7().hex[-10:]}@example.com"


def apply_to(client: TestClient, job_id: str, stage: str = "applied") -> None:
    made = client.post("/api/v1/applications", json={"job_id": job_id}).json()
    moved = client.patch(
        f"/api/v1/applications/{made['id']}",
        json={"stage": stage},
        headers={"If-Match": f'"{made["version"]}"'},
    )
    assert moved.status_code == 200, moved.text


def test_j4b_a_new_person_sees_the_default_split_and_no_suggestion(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        body = client.get(URL).json()
    assert body["plan"] == {"shares": NOW, "approved_at": None}
    assert [r["channel"] for r in body["rows"]] == list(NOW)
    assert all(r["applications"] == 0 for r in body["rows"])
    assert body["suggestion"] is None
    assert body["why"][0].startswith("Too few applications")
    assert body["history"] == []


def test_j4b_approving_keeps_the_split_and_its_history(world: World) -> None:
    with signed_in_client(fresh_email()) as client:
        first = client.post(f"{URL}/plan", json={"shares": SPLIT})
        second = client.post(f"{URL}/plan", json={"shares": NOW})
        body = client.get(URL).json()
    with signed_in_client("meera@example.com") as meera:
        hers = meera.get(URL).json()
    assert (first.status_code, second.status_code) == (201, 201)
    assert body["plan"]["shares"] == NOW
    assert body["plan"]["approved_at"] is not None
    assert [h["shares"] for h in body["history"]] == [NOW, SPLIT]  # newest first
    assert all(h["shares"] != SPLIT for h in hers["history"])


@pytest.mark.parametrize(
    "shares",
    [
        {**SPLIT, "other": 4},  # adds up to 99
        {k: v for k, v in SPLIT.items() if k != "other"},  # a channel missing
        {**SPLIT, "telegram": 0},  # an unknown channel
        {**SPLIT, "other": -5, "referral": 15},  # below zero
    ],
)
def test_j4b_a_split_must_name_every_channel_and_add_up_to_100(
    world: World, shares: dict[str, int]
) -> None:
    with signed_in_client(fresh_email()) as client:
        refused = client.post(f"{URL}/plan", json={"shares": shares})
    assert refused.status_code == 422


@pytest.mark.anyio
async def test_j4b_applications_are_counted_by_the_channel_of_their_job(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    markers = [await seed(ingest_pool), await seed(ingest_pool)]
    with signed_in_client(fresh_email()) as client:
        jobs = [
            item["id"]
            for marker in markers
            for item in client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"]
        ]
        for job in jobs[:4]:
            apply_to(client, job)
        apply_to(client, jobs[4], "screening")  # an answer
        client.post("/api/v1/applications", json={"job_id": jobs[5]})  # saved, never sent
        rows = {r["channel"]: r for r in client.get(URL).json()["rows"]}
    # The company's own board lists these jobs, so they come from the direct employer.
    assert (rows["direct_employer"]["applications"], rows["direct_employer"]["answers"]) == (5, 1)
    assert rows["direct_employer"]["rate"]["text"].startswith("1 of 5")


def test_j4b_a_small_pool_never_gives_a_negative_share() -> None:
    # Found by the reviewer: 4 judged channels share only 14%, less than 4 floors of 5%.
    now = {
        "direct_employer": 2,
        "staffing_vendor": 1,
        "vendor_mail": 86,
        "referral": 1,
        "other": 10,
    }
    counts = {
        "direct_employer": (24, 19),
        "staffing_vendor": (36, 10),
        "vendor_mail": (3, 0),
        "referral": (18, 1),
        "other": (37, 3),
    }
    suggested, _ = plan.suggest(now, counts)
    assert suggested is not None
    assert min(suggested.values()) >= 0
    assert sum(suggested.values()) == 100


def test_j4b_any_split_and_counts_keep_the_rules() -> None:
    rng = random.Random(20261209)  # noqa: S311 (test data, not security)
    channels = list(NOW)
    for _ in range(5000):
        cuts = sorted(rng.randint(0, 100) for _ in range(len(channels) - 1))
        parts = [b - a for a, b in zip([0, *cuts], [*cuts, 100], strict=True)]
        now = dict(zip(channels, parts, strict=True))
        counts = {}
        for c in channels:
            n = rng.randint(0, 40)
            counts[c] = (n, rng.randint(0, n))
        suggested, _ = plan.suggest(now, counts)
        if suggested is None:
            continue
        judged = [c for c in channels if counts[c][0] >= 5]
        assert sum(suggested.values()) == 100
        assert min(suggested.values()) >= 0
        assert all(suggested[c] == now[c] for c in channels if c not in judged)
        if sum(now[c] for c in judged) >= 5 * len(judged):
            assert all(suggested[c] >= 5 for c in judged)
