"""The free brain: a model on this Mac behind Ollama's OpenAI-compatible /v1 endpoint.

Same Model interface as AnthropicModel, so every guard in service.py still runs unchanged (the
Remote OK rule, the per-user caps, the pause switch, the fabrication gates). Call() has already
redacted secrets. The address is checked to be this Mac in settings. One call at a time, so the
Mac's CPU is never flooded. An answer that is not a JSON object with the schema's required keys
is asked for once more, then the run fails honestly. Nothing here logs the prompt or the answer.
"""

import asyncio
import json
import re
from typing import Any

import httpx2

from careeros_api.tailor.ai import AiFailedError, Call

TIMEOUT_SECONDS = 300  # a 9B model on a laptop is slow; the cap is still a cap
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL)
_ASK_AGAIN = "\n\nAnswer again with ONLY the JSON object, in exactly the requested shape."


class LocalModel:
    def __init__(self, url: str, model: str, http_client: httpx2.AsyncClient | None = None) -> None:
        self._endpoint = f"{url.rstrip('/')}/v1/chat/completions"
        self._model = model
        self._client = http_client or httpx2.AsyncClient(timeout=TIMEOUT_SECONDS, trust_env=False)
        self._one_at_a_time = asyncio.Semaphore(1)

    async def ask(self, call: Call) -> str:
        async with self._one_at_a_time:
            for attempt in (1, 2):
                text = await self._once(call, retry=attempt == 2)
                if _fits(text, call.schema):
                    return text
        raise AiFailedError("local_ai_invalid")

    async def _once(self, call: Call, retry: bool) -> str:
        fmt: dict[str, Any] = (
            {"type": "json_object"}
            if retry
            else {"type": "json_schema", "json_schema": {"name": "answer", "schema": call.schema}}
        )
        body = {
            "model": self._model,
            "messages": [
                {"role": "system", "content": call.system},
                {"role": "user", "content": call.prompt + (_ASK_AGAIN if retry else "")},
            ],
            "response_format": fmt,
            "max_tokens": call.max_tokens,
            "temperature": 0,
            "reasoning_effort": "none",  # a "thinking" model would be many times slower
        }
        try:
            reply = await self._client.post(self._endpoint, json=body)
            reply.raise_for_status()
            choice = reply.json()["choices"][0]
            content = choice["message"]["content"]
        except (httpx2.HTTPError, ValueError, KeyError, IndexError, TypeError) as exc:
            raise AiFailedError("local_ai_unreachable") from exc
        if choice.get("finish_reason") == "length" or not isinstance(content, str):
            return ""  # cut off: never data
        return _THINK.sub("", content).strip()


def _fits(text: str, schema: dict[str, Any]) -> bool:
    # shortcut: top-level shape only; the pydantic models in drafting.py and letter.py go deeper.
    try:
        found = json.loads(text)
    except ValueError:
        return False
    return isinstance(found, dict) and all(k in found for k in schema.get("required", []))


async def reachable(url: str, http_client: httpx2.AsyncClient | None = None) -> bool:
    """Does the local server answer? (Settings shows it.) Never raises."""
    try:
        async with http_client or httpx2.AsyncClient(timeout=2, trust_env=False) as client:
            return (await client.get(f"{url.rstrip('/')}/v1/models")).is_success
    except httpx2.HTTPError:
        return False
