"""The match sort: jobs closest in meaning to the person's own newest resume first, then newest;
jobs without a vector yet come last. The model is replaced by the same word-hash fake as the
job vector tests, so "sharing words" means "close in meaning" here."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import uuid7

import pytest
from fastapi.testclient import TestClient
from psycopg_pool import AsyncConnectionPool

from careeros_api.jobs.schemas import RawJob
from careeros_api.platform import embed
from tests.conftest import World
from tests.jobs.test_job_vectors import embed_all, fake_embed
from tests.jobs.test_store import new_board, save
from tests.support.client import signed_in_client
from tests.support.files import pdf_with_lines

pytestmark = pytest.mark.anyio

SEARCH = "/api/v1/jobs/search"
RESUME = ("Ravi Kumar", "Data engineer: Spark, Airflow and Kafka pipelines on AWS.")


class FakeModel:
    """Stands in for the model the API loads on first use; counts what it was asked."""

    def __init__(self) -> None:
        self.texts: list[str] = []

    async def get(self) -> embed.Embed:
        def run(texts: Sequence[str]) -> list[list[float]]:
            self.texts.extend(texts)
            return fake_embed(texts)

        return run


def upload(client: TestClient, *lines: str) -> None:
    pdf = pdf_with_lines(*lines)
    made = client.post("/api/v1/resumes", files={"file": ("cv.pdf", pdf, "application/pdf")})
    assert made.status_code == 201, made.text


def job(marker: str, key: str, text: str) -> RawJob:
    return RawJob(
        source_job_id=f"{marker}-{key}",
        title=f"Role {key} {marker}",
        url=f"https://jobs.example.com/{marker}/{key}",
        text=text,
    )


def pages(client: TestClient, marker: str) -> list[dict[str, Any]]:
    """Every card of the match sort, one per page, following the page links."""
    cards: list[dict[str, Any]] = []
    params: dict[str, Any] = {"sort": "match", "q": marker, "limit": 1}
    for _ in range(20):  # a page link that does not move on fails here instead of looping
        answer = client.get(SEARCH, params=params)
        assert answer.status_code == 200, answer.text
        body = answer.json()
        cards += body["items"]
        if body["next_cursor"] is None:
            return cards
        params["cursor"] = body["next_cursor"]
    raise AssertionError("the page links never ended")


async def test_b18_closest_to_the_resume_first_and_jobs_without_a_vector_last(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    board = await new_board(ingest_pool)
    marker = f"zm{uuid7().hex[-10:]}"
    at = datetime.now(UTC)
    await save(
        ingest_pool,
        board,
        [
            job(marker, "nurse", "Night shift nurse for patient care on a hospital ward."),
            job(marker, "data", "Spark, Airflow and Kafka pipelines on AWS for a data engineer."),
            job(marker, "mixed", "Analyst on AWS with some Spark, mostly patient reports."),
        ],
        at,
    )
    await embed_all(ingest_pool)
    await save(ingest_pool, board, [job(marker, "late", "Spark Airflow Kafka AWS pipelines.")], at)
    model = FakeModel()
    client_email = f"match-{uuid7().hex[-10:]}@example.com"
    with signed_in_client(client_email) as client:
        client.app.state.embedder = model  # type: ignore[attr-defined]
        upload(client, *RESUME)
        cards = pages(client, marker)
    # "late" shares the most words but has no vector yet: it comes last until the worker runs.
    assert [c["title"].split()[1] for c in cards] == ["data", "mixed", "nurse", "late"]
    close = [c["resume_closeness"] for c in cards]
    assert close[3] is None  # not compared yet: no number made up
    assert 1 >= close[0] > close[1] > close[2] >= -1
    assert all(round(c, 3) == c for c in close[:3])
    with signed_in_client(client_email) as client:
        newest = client.get(SEARCH, params={"q": marker}).json()["items"]
    assert len(newest) == 4
    assert all(c["resume_closeness"] is None for c in newest)  # only the match sort compares
    assert all(RESUME[1] in text for text in model.texts)  # the person's own resume, each page


async def test_b18_another_sort_s_page_link_is_refused(world: World) -> None:
    with signed_in_client(f"match-{uuid7().hex[-10:]}@example.com") as client:
        client.app.state.embedder = FakeModel()  # type: ignore[attr-defined]
        upload(client, *RESUME)
        quality = client.get(SEARCH, params={"sort": "quality", "limit": 1}).json()
        newest = client.get(SEARCH, params={"limit": 1}).json()
        for link in (quality["next_cursor"], newest["next_cursor"]):
            assert link is not None
            answer = client.get(SEARCH, params={"sort": "match", "cursor": link})
            assert answer.status_code == 422
            assert answer.json()["error"]["code"] == "validation_failed"


def test_b18_match_needs_a_resume_of_your_own(world: World) -> None:
    # Meera has a resume in her own workspace; Ravi's search never borrows it.
    with signed_in_client(f"meera-{uuid7().hex[-10:]}@example.com") as meera:
        upload(meera, *RESUME)
    with signed_in_client(f"ravi-{uuid7().hex[-10:]}@example.com") as client:
        client.app.state.embedder = FakeModel()  # type: ignore[attr-defined]
        answer = client.get(SEARCH, params={"sort": "match"})
        newest = client.get(SEARCH)
    assert answer.status_code == 409
    assert answer.json()["error"]["code"] == "resume_required"
    assert newest.status_code == 200


def test_b18_match_without_the_model_files_is_not_configured(world: World, tmp_path: Path) -> None:
    with signed_in_client(
        f"match-{uuid7().hex[-10:]}@example.com", embed_model_dir=tmp_path
    ) as client:
        upload(client, *RESUME)
        answer = client.get(SEARCH, params={"sort": "match"})
    assert answer.status_code == 503
    assert answer.json()["error"]["code"] == "not_configured"


def test_b18_match_sort_needs_sign_in(world: World) -> None:
    with signed_in_client("ravi@example.com") as client:
        client.cookies.clear()
        assert client.get(SEARCH, params={"sort": "match"}).status_code == 401


async def test_b18_jobs_with_equal_closeness_page_once_each_newest_first(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    board = await new_board(ingest_pool)
    marker = f"zt{uuid7().hex[-10:]}"
    at = datetime.now(UTC)
    same = "Spark and Airflow pipelines."
    # Same title and text, so the same vector and the same score: only the date and id differ.
    twins = [
        RawJob(
            source_job_id=f"{marker}-{n}",
            title=f"Data Engineer {marker}",
            url=f"https://jobs.example.com/{marker}/{n}",
            text=same,
            posted_at=at - timedelta(days=days),
        )
        for n, days in enumerate((3, 1, 1, 2, 1))
    ]
    await save(ingest_pool, board, twins, at)
    await embed_all(ingest_pool)
    with signed_in_client(f"match-{uuid7().hex[-10:]}@example.com") as client:
        client.app.state.embedder = FakeModel()  # type: ignore[attr-defined]
        upload(client, *RESUME)
        cards = pages(client, marker)
    assert len({c["id"] for c in cards}) == len(cards) == 5
    dates = [c["posted_at"] for c in cards]
    assert dates == sorted(dates, reverse=True)
    same_day = [c["id"] for c in cards[:3]]  # three posted the same day: highest id first
    assert same_day == sorted(same_day, reverse=True)
