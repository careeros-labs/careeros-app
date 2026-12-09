"""One call to Claude that must answer JSON in a given shape.

Structured output (output_config.format), never a forced tool. The answer is used only when the
model finished normally; a refusal or a cut-off answer is a failure, never data. The SDK retries
a busy or failed call once with back-off. Nothing here logs the prompt, the answer or the key.
"""

from dataclasses import dataclass
from typing import Any, Protocol

import anthropic
import httpx2
from anthropic.types import OutputConfigParam

TIMEOUT_SECONDS = 90


@dataclass(frozen=True)
class Call:
    model: str
    system: str
    prompt: str
    schema: dict[str, Any]
    max_tokens: int
    think: bool


class AiFailedError(Exception):
    """code is a stable task error code: upstream_unavailable, ai_output_invalid or ai_paused."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class Model(Protocol):
    async def ask(self, call: Call) -> str:
        """The answer's JSON text."""
        ...


class AnthropicModel:
    def __init__(self, api_key: str, http_client: httpx2.AsyncClient | None = None) -> None:
        self._client = anthropic.AsyncAnthropic(
            api_key=api_key, timeout=TIMEOUT_SECONDS, max_retries=1, http_client=http_client
        )

    async def ask(self, call: Call) -> str:
        output: OutputConfigParam = {"format": {"type": "json_schema", "schema": call.schema}}
        if call.think:
            output["effort"] = "medium"
        try:
            message = await self._client.messages.create(
                model=call.model,
                max_tokens=call.max_tokens,
                system=call.system,
                messages=[{"role": "user", "content": call.prompt}],
                output_config=output,
                thinking={"type": "adaptive"} if call.think else anthropic.omit,
            )
        except anthropic.APIError as exc:
            raise AiFailedError("upstream_unavailable") from exc
        if message.stop_reason != "end_turn":
            raise AiFailedError("ai_output_invalid")
        texts = [block.text for block in message.content if block.type == "text"]
        if len(texts) != 1:
            raise AiFailedError("ai_output_invalid")
        return texts[0]
