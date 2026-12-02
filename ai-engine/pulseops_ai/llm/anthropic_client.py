"""Anthropic API adapter. Structured output is forced through a single tool call."""

import time
from typing import Any

from pydantic import ValidationError

from .base import CallRecord, LLMError, T


class AnthropicLLM:
    def __init__(
        self,
        model: str,
        api_key: str | None = None,
        client: Any = None,
        timeout: float = 30.0,
        max_retries: int = 2,
    ):
        if client is None:
            import anthropic

            client = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=max_retries)
        self._client = client
        self.model = model
        self.calls: list[CallRecord] = []

    def generate_structured(
        self, *, system: str, user: str, schema: type[T], max_tokens: int = 800
    ) -> T:
        tool = {
            "name": "submit_result",
            "description": "Submit the final structured result.",
            "input_schema": schema.model_json_schema(),
        }
        prompt = user
        last_error: Exception | None = None
        for _attempt in range(2):  # one retry if the output fails validation
            start = time.perf_counter()
            resp = self._client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": prompt}],
                tools=[tool],
                tool_choice={"type": "tool", "name": "submit_result"},
            )
            self.calls.append(
                CallRecord(
                    self.model,
                    resp.usage.input_tokens,
                    resp.usage.output_tokens,
                    time.perf_counter() - start,
                )
            )
            for block in resp.content:
                if getattr(block, "type", None) == "tool_use":
                    try:
                        return schema.model_validate(block.input)
                    except ValidationError as exc:
                        last_error = exc
            prompt = f"{user}\n\nYour previous answer was invalid ({last_error}). Fix it."
        raise LLMError(f"No valid structured output after retry: {last_error}")
