"""Adapter for any OpenAI-compatible /chat/completions endpoint (Ollama, Groq, Gemini, ...)."""

import json
import time

import httpx
from pydantic import ValidationError

from .base import CallRecord, LLMError, T


def _extract_json(text: str) -> dict:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("no JSON object in reply")
    return json.loads(text[start : end + 1])


class OpenAICompatLLM:
    def __init__(
        self,
        model: str,
        base_url: str,
        api_key: str = "",
        timeout: float = 60.0,
        transport: httpx.BaseTransport | None = None,
    ):
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"), headers=headers, timeout=timeout, transport=transport
        )
        self.model = model
        self.calls: list[CallRecord] = []

    def generate_structured(
        self, *, system: str, user: str, schema: type[T], max_tokens: int = 800
    ) -> T:
        schema_text = json.dumps(schema.model_json_schema())
        full_system = (
            f"{system}\n\nRespond with ONLY a JSON object that matches this JSON schema:\n"
            f"{schema_text}"
        )
        prompt = user
        last_error: Exception | None = None
        for _attempt in range(2):
            start = time.perf_counter()
            resp = self._http.post(
                "/chat/completions",
                json={
                    "model": self.model,
                    "max_tokens": max_tokens,
                    "temperature": 0,
                    "messages": [
                        {"role": "system", "content": full_system},
                        {"role": "user", "content": prompt},
                    ],
                },
            )
            resp.raise_for_status()
            data = resp.json()
            usage = data.get("usage", {})
            self.calls.append(
                CallRecord(
                    self.model,
                    usage.get("prompt_tokens", 0),
                    usage.get("completion_tokens", 0),
                    time.perf_counter() - start,
                )
            )
            content = data["choices"][0]["message"]["content"] or ""
            try:
                return schema.model_validate(_extract_json(content))
            except (ValueError, ValidationError) as exc:
                last_error = exc
                prompt = f"{user}\n\nYour previous answer was invalid ({exc}). Return valid JSON."
        raise LLMError(f"No valid structured output after retry: {last_error}")
