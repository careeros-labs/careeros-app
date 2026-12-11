"""CO-TLR-08: a draft answer to a screening question, from the person's own stories only.
Rules first; an optional local model may only reword; legal questions are code-only (H2)."""

import json
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid7

import httpx2
import pytest
from psycopg_pool import AsyncConnectionPool

from careeros_api.evidence.schemas import EvidenceOut
from careeros_api.tailor import screening
from careeros_api.tailor.local_ai import LocalModel
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.support.jobs import seed

pytestmark = pytest.mark.anyio

SPARK = "Rewrote the joins in Spark and partitioned by day."
RESULT = "Loads finish in 40 minutes."


def story(action: str, verified: bool = True, **more: Any) -> EvidenceOut:
    now = datetime.now(UTC)
    return EvidenceOut(
        id=uuid7(),
        origin="typed",
        verified=verified,
        source_line=None,
        version=1,
        created_at=now,
        updated_at=now,
        action=action,
        **more,
    )


def fake(*sentences: dict[str, Any]) -> tuple[LocalModel, list[Any]]:
    seen: list[Any] = []

    def reply(request: httpx2.Request) -> httpx2.Response:
        seen.append(json.loads(request.content))
        content = json.dumps({"sentences": list(sentences)})
        return httpx2.Response(200, json={"choices": [{"message": {"content": content}}]})

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(reply))
    return LocalModel("http://127.0.0.1:9", "fake", client), seen


def down() -> LocalModel:
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(lambda r: httpx2.Response(500)))
    return LocalModel("http://127.0.0.1:9", "fake", client)


Q = "Describe your experience with Spark."


def test_the_rules_quote_the_evidence_line_and_say_sure() -> None:
    item = story(SPARK, result=RESULT, skills=["Spark"])
    draft = screening.rules_draft(Q, 500, [item, story("Cooked dinner.")])
    assert draft.kind == "answer"
    assert draft.certainty == "sure"
    assert draft.text is not None
    assert SPARK in draft.text
    assert draft.evidence[0].quote == SPARK
    assert draft.evidence[0].id == item.id


def test_an_unconfirmed_story_is_only_fairly_sure() -> None:
    draft = screening.rules_draft(Q, 500, [story(SPARK, verified=False)])
    assert draft.kind == "answer"
    assert draft.certainty == "fairly_sure"


def test_no_matching_story_gives_no_answer_never_a_guess() -> None:
    draft = screening.rules_draft(Q, 500, [story("Cooked dinner.")])
    assert (draft.kind, draft.text, draft.certainty, draft.evidence) == (
        "no_evidence",
        None,
        None,
        [],
    )


def test_the_length_limit_means_a_whole_line_or_nothing() -> None:
    assert screening.rules_draft(Q, len(SPARK), [story(SPARK)]).text == SPARK
    short = screening.rules_draft(Q, len(SPARK) - 1, [story(SPARK)])
    assert short.kind == "no_evidence"


@pytest.mark.parametrize(
    "question",
    [
        "Are you legally authorized to work in the United States?",
        "Will you now or in the future require visa sponsorship?",
        "What is your gender?",
        "Are you a US citizen, and do you need sponsorship for Spark work?",
    ],
)
def test_legal_questions_are_code_only(question: str) -> None:
    draft = screening.rules_draft(question, 500, [story(SPARK)])
    assert draft.kind == "legal"
    assert draft.text == screening.LEGAL_REPLY == "legal: answered by code only"
    assert draft.evidence == []
    assert draft.certainty is None


async def test_the_model_may_only_keep_sentences_the_cited_story_supports() -> None:
    item = story(SPARK)
    base = screening.rules_draft(Q, 500, [item])
    model, seen = fake(
        {"text": "I rewrote the joins in Spark.", "evidence": ["E1"]},
        {"text": "I led a team of 40 engineers at Google.", "evidence": ["E1"]},
        {"text": "I partitioned data by day.", "evidence": []},
        {"text": "I partitioned data by day.", "evidence": ["E9"]},
    )
    draft, used = await screening.refine(model, "fake", Q, 500, base, [item])
    assert used
    assert draft.certainty == "estimate"
    assert draft.reworded
    assert draft.text == "I rewrote the joins in Spark."
    assert draft.evidence[0].quote == SPARK
    assert Q in seen[0]["messages"][1]["content"]  # the question went in as data


async def test_all_sentences_dropped_keeps_the_rules_draft() -> None:
    item = story(SPARK)
    base = screening.rules_draft(Q, 500, [item])
    model, _ = fake({"text": "I led 40 engineers at Google.", "evidence": ["E1"]})
    assert await screening.refine(model, "fake", Q, 500, base, [item]) == (base, False)


async def test_the_model_text_is_cut_to_the_limit_by_whole_sentences() -> None:
    item = story(SPARK, result=RESULT)
    base = screening.rules_draft(Q, 500, [item])
    model, _ = fake(
        {"text": "I rewrote the joins in Spark.", "evidence": ["E1"]},
        {"text": "Loads finish in 40 minutes.", "evidence": ["E1"]},
    )
    draft, used = await screening.refine(model, "fake", Q, 35, base, [item])
    assert used
    assert draft.text == "I rewrote the joins in Spark."


async def test_an_unreachable_model_keeps_the_rules_draft() -> None:
    item = story(SPARK)
    base = screening.rules_draft(Q, 500, [item])
    assert await screening.refine(down(), "fake", Q, 500, base, [item]) == (base, False)


async def test_a_legal_question_never_reaches_the_model() -> None:
    item = story(SPARK)
    q = "Do you require visa sponsorship?"
    base = screening.rules_draft(q, 500, [item])
    model, seen = fake({"text": "No.", "evidence": ["E1"]})
    assert await screening.refine(model, "fake", q, 500, base, [item]) == (base, False)
    assert seen == []


STORY = {"action": SPARK, "skills": ["Spark"], "where": "Example Bank"}


async def test_the_endpoint_drafts_each_question_and_sends_nothing(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(f"ravi-{uuid7().hex[-8:]}@example.com") as client:
        job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
        app = client.post("/api/v1/applications", json={"job_id": job["id"]}).json()
        client.post("/api/v1/evidence", json=STORY)
        path = f"/api/v1/applications/{app['id']}/screening-answers"
        body = {
            "questions": [
                {"question": Q},
                {"question": "Do you need visa sponsorship?"},
                {"question": "Describe your Kubernetes work.", "max_chars": 300},
            ]
        }
        got = client.post(path, json=body)
        assert got.status_code == 200, got.text
        out = got.json()
        assert out["ai"] == "off"
        assert [i["kind"] for i in out["items"]] == ["answer", "legal", "no_evidence"]
        assert out["items"][0]["certainty"] == "sure"
        assert out["items"][1]["text"] == "legal: answered by code only"

        # a second person cannot reach this application, and nobody signed out can
        with signed_in_client(f"meera-{uuid7().hex[-8:]}@example.com") as other:
            assert other.post(path, json=body).status_code == 404
        client.cookies.clear()
        assert client.post(path, json=body).status_code == 401


async def test_the_local_model_reword_is_marked_estimate(
    ingest_pool: AsyncConnectionPool, world: World
) -> None:
    marker = await seed(ingest_pool)
    with signed_in_client(f"ravi-{uuid7().hex[-8:]}@example.com") as client:
        job = client.get("/api/v1/jobs/search", params={"q": marker}).json()["items"][0]
        app = client.post("/api/v1/applications", json={"job_id": job["id"]}).json()
        client.post("/api/v1/evidence", json=STORY)
        path = f"/api/v1/applications/{app['id']}/screening-answers"
        model, _ = fake({"text": "I rewrote the joins in Spark.", "evidence": ["E1"]})
        state = client.app.state  # type: ignore[attr-defined]
        state.screening_model = model
        assert client.post(path, json={"questions": [{"question": Q}]}).json()["ai"] == "off"
        state.settings = state.settings.model_copy(update={"ai_provider": "local"})
        out = client.post(path, json={"questions": [{"question": Q}]}).json()
        assert out["ai"] == "used"
        assert out["items"][0]["certainty"] == "estimate"
        assert out["items"][0]["text"] == "I rewrote the joins in Spark."
        assert UUID(out["items"][0]["evidence"][0]["id"])
