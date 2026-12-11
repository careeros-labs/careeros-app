"""The free brain (CAREEROS_AI_PROVIDER=local): a fake OpenAI-compatible server, never a real model.
Every guard of the Claude path must hold here too."""

import json
from typing import Any
from uuid import uuid7

import httpx2
import psycopg
import pytest
from pydantic import ValidationError

from careeros_api.settings import Settings
from careeros_api.tailor.ai import AiFailedError, Call
from careeros_api.tailor.local_ai import LocalModel
from tests.conftest import World
from tests.support.client import signed_in_client
from tests.tailor.test_tailoring import GOOD, edit, setup, start, tailor, work

pytestmark = pytest.mark.anyio

LOCAL: dict[str, Any] = {"ai_provider": "local", "local_ai_url": "http://127.0.0.1:9"}
DRAFT = json.dumps({"changes": GOOD})
VERDICTS = json.dumps(
    {"verdicts": [{"id": i, "supported": True, "unsupported_claims": []} for i in range(20)]}
)
SCHEMA = {"type": "object", "required": ["changes"]}


def server(*replies: str | Exception) -> tuple[LocalModel, list[dict[str, Any]]]:
    """A model wired to a fake /v1/chat/completions that answers the replies in order."""
    sent: list[dict[str, Any]] = []
    queue = list(replies)

    def handle(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/v1/chat/completions"
        assert "authorization" not in request.headers  # no key ever goes to a local model
        sent.append(json.loads(request.content))
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        body = {"choices": [{"message": {"content": reply}, "finish_reason": "stop"}]}
        return httpx2.Response(200, json=body)

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handle))
    return LocalModel("http://127.0.0.1:11434", "qwen-test", client), sent


async def test_a_good_answer_runs_the_whole_tailoring(pools: Any, world: World) -> None:
    model, sent = server(DRAFT, VERDICTS)
    with signed_in_client("ravi.local@example.com", **LOCAL) as client:
        task, document = await tailor(client, pools, model)  # type: ignore[arg-type]
    assert task["state"] == "succeeded"
    assert document is not None
    assert len(document["changes"]) == 2
    assert sent[0]["model"] == "qwen-test"
    assert sent[0]["response_format"]["type"] == "json_schema"


async def test_bad_json_is_asked_once_more_then_used() -> None:
    model, sent = server("Sure! here it is", DRAFT)
    call = Call("claude-x", "sys", "data", SCHEMA, 100, think=True)
    assert await model.ask(call) == DRAFT
    assert [s["response_format"]["type"] for s in sent] == ["json_schema", "json_object"]


async def test_bad_json_twice_fails_honestly() -> None:
    model, sent = server("nope", '{"wrong": 1}')
    with pytest.raises(AiFailedError) as failed:
        await model.ask(Call("m", "s", "p", SCHEMA, 100, think=False))
    assert (failed.value.code, len(sent)) == ("local_ai_invalid", 2)


async def test_thinking_text_is_removed() -> None:
    model, _ = server(f"<think>hmm</think>{DRAFT}")
    assert await model.ask(Call("m", "s", "p", SCHEMA, 100, think=True)) == DRAFT


async def test_server_down_is_an_honest_error_and_not_retried(pools: Any, world: World) -> None:
    model, sent = server(httpx2.ConnectError("refused"))
    with signed_in_client("ravi.down@example.com", **LOCAL) as client:
        task, document = await tailor(client, pools, model)  # type: ignore[arg-type]
    code = task["error"]["code"]
    assert (task["state"], code, document) == ("failed", "local_ai_unreachable", None)
    assert len(sent) == 1
    assert "Ollama" in task["error"]["message"]


async def test_remote_ok_text_never_reaches_the_local_model_either(
    pools: Any, world: World, admin_db: str
) -> None:
    model, sent = server()
    with signed_in_client("ravi.noai@example.com", **LOCAL) as client:
        s = await setup(client, pools[0])
        with psycopg.connect(admin_db, autocommit=True) as conn:
            conn.execute("UPDATE jobs SET source = 'remoteok' WHERE id = %s", (s.job_id,))
        refused = start(client, s)
        await work(pools[1], pools[2], model)
    assert (refused.status_code, refused.json()["error"]["code"]) == (409, "ai_not_allowed_for_job")
    assert sent == []


async def test_an_invented_licence_is_still_blocked(pools: Any, world: World) -> None:
    invented = edit("add", 8, "Licensed Professional Engineer (PE)", [8])
    model, _ = server(json.dumps({"changes": [invented, GOOD[1]]}), VERDICTS)
    with signed_in_client("ravi.fake@example.com", **LOCAL) as client:
        _, document = await tailor(client, pools, model)  # type: ignore[arg-type]
    assert document is not None
    assert [c["after"] for c in document["changes"]] == [GOOD[1]["text"]]
    assert document["refused_changes"] == 1


def test_settings_shows_which_brain_and_whether_it_answers(world: World) -> None:
    with signed_in_client("ravi.line@example.com", **LOCAL, local_ai_model="qwen3.5:9b") as client:
        found = client.get("/api/v1/usage").json()
    assert found["ai_provider"] == "local"
    assert found["ai_label"] == "free model on this Mac (qwen3.5:9b)"
    assert found["ai_reachable"] is False  # nothing listens on port 9


def test_a_local_address_off_this_mac_is_refused() -> None:
    with pytest.raises(ValidationError):
        Settings(local_ai_url="http://ai.example.com:11434")
    assert Settings(local_ai_url="http://localhost:11434/").local_ai_url == "http://localhost:11434"
    with pytest.raises(ValidationError):
        Settings(local_ai_url="file://localhost/etc/passwd")


def test_a_proxy_in_the_environment_is_never_used(monkeypatch: pytest.MonkeyPatch) -> None:
    # A proxy setting would send the prompt off this Mac even to 127.0.0.1.
    monkeypatch.setenv("ALL_PROXY", "http://proxy.example.com:3128")
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.example.com:3128")
    model = LocalModel("http://127.0.0.1:11434", "qwen3.5:9b")
    transport = model._client._transport_for_url(
        httpx2.URL("http://127.0.0.1:11434/v1/chat/completions")
    )
    pool: Any = transport  # the proxy, if any, sits in the transport's connection pool
    assert "Proxy" not in type(pool._pool).__name__


def test_local_tailoring_needs_no_anthropic_key(world: World) -> None:
    with signed_in_client("ravi.nokey@example.com", anthropic_api_key=None, **LOCAL) as client:
        answer = client.post(
            f"/api/v1/jobs/{uuid7()}/tailor",
            json={"resume_id": str(uuid7())},
            headers={"Idempotency-Key": str(uuid7())},
        )
    assert answer.json()["error"]["code"] != "not_configured"
