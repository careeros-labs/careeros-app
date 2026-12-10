"""The Anthropic client, against a fake transport: no request ever leaves the test."""

import json
from typing import Any

import httpx2
import pytest

from careeros_api.tailor.ai import AiFailedError, AnthropicModel, Call

pytestmark = pytest.mark.anyio

SCHEMA = {"type": "object", "properties": {}, "additionalProperties": False}


def answer(stop_reason: str = "end_turn", text: str = '{"changes": []}') -> dict[str, Any]:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-sonnet-5-5",
        "content": [{"type": "text", "text": text}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 5},
    }


def model_with(*replies: httpx2.Response) -> tuple[AnthropicModel, list[dict[str, Any]]]:
    sent: list[dict[str, Any]] = []
    queue = list(replies)

    def handle(request: httpx2.Request) -> httpx2.Response:
        sent.append(json.loads(request.content))
        return queue.pop(0)

    client = httpx2.AsyncClient(transport=httpx2.MockTransport(handle))
    return AnthropicModel("test-key-not-real", http_client=client), sent


def call(think: bool) -> Call:
    return Call("claude-sonnet-5-5", "system words", "data words", SCHEMA, 4000, think)


async def test_co_tlr_01_draft_asks_for_json_with_adaptive_thinking() -> None:
    model, sent = model_with(httpx2.Response(200, json=answer()))
    assert await model.ask(call(think=True)) == '{"changes": []}'
    body = sent[0]
    assert body["thinking"] == {"type": "adaptive"}
    assert body["output_config"] == {
        "effort": "medium",
        "format": {"type": "json_schema", "schema": SCHEMA},
    }
    assert not {"tools", "tool_choice"} & body.keys()
    assert body["system"] == "system words"
    assert body["max_tokens"] == 4000


async def test_co_tlr_12_check_sends_no_thinking() -> None:
    model, sent = model_with(httpx2.Response(200, json=answer()))
    await model.ask(call(think=False))
    assert "thinking" not in sent[0]
    assert sent[0]["output_config"] == {"format": {"type": "json_schema", "schema": SCHEMA}}


async def test_co_tlr_01_one_retry_after_a_busy_answer_then_fail() -> None:
    busy = httpx2.Response(529, json={"type": "error", "error": {"type": "overloaded_error"}})
    model, sent = model_with(busy, httpx2.Response(200, json=answer()))
    assert await model.ask(call(think=False)) == '{"changes": []}'
    model, sent = model_with(busy, busy, busy)
    with pytest.raises(AiFailedError) as failed:
        await model.ask(call(think=False))
    assert (failed.value.code, len(sent)) == ("upstream_unavailable", 2)


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
async def test_co_tlr_01_a_refused_or_cut_answer_is_never_used(stop: str) -> None:
    model, _ = model_with(httpx2.Response(200, json=answer(stop_reason=stop)))
    with pytest.raises(AiFailedError) as failed:
        await model.ask(call(think=False))
    assert failed.value.code == "ai_output_invalid"
