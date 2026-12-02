import json
from types import SimpleNamespace

import httpx
import pytest

from pulseops_ai.llm.anthropic_client import AnthropicLLM
from pulseops_ai.llm.base import LLMError
from pulseops_ai.llm.factory import get_llm
from pulseops_ai.llm.fake import FakeLLM
from pulseops_ai.llm.openai_compat import OpenAICompatLLM
from pulseops_ai.models import RCAResult

VALID = {
    "category": "error_rate_spike",
    "probable_root_cause": "5xx spike",
    "confidence": 0.8,
    "evidence": ["error_ratio=0.45"],
    "runbook_citations": [],
    "recommended_action": "restart_workload",
    "action_rationale": "single failing pod",
}


class StubAnthropic:
    """Mimics anthropic.Anthropic().messages.create() with scripted tool_use answers."""

    def __init__(self, inputs):
        self._inputs = list(inputs)
        self.messages = SimpleNamespace(create=self._create)
        self.requests = []

    def _create(self, **kwargs):
        self.requests.append(kwargs)
        block = SimpleNamespace(type="tool_use", input=self._inputs.pop(0))
        return SimpleNamespace(
            content=[block], usage=SimpleNamespace(input_tokens=11, output_tokens=7)
        )


def test_anthropic_returns_validated_result_and_records_usage():
    stub = StubAnthropic([VALID])
    llm = AnthropicLLM(model="m", client=stub)
    out = llm.generate_structured(system="s", user="u", schema=RCAResult)
    assert out.category == "error_rate_spike"
    assert llm.calls[0].input_tokens == 11 and llm.calls[0].output_tokens == 7
    assert stub.requests[0]["tool_choice"] == {"type": "tool", "name": "submit_result"}


def test_anthropic_retries_once_on_invalid_output():
    stub = StubAnthropic([{"category": "nonsense"}, VALID])
    llm = AnthropicLLM(model="m", client=stub)
    assert llm.generate_structured(system="s", user="u", schema=RCAResult).confidence == 0.8
    assert len(llm.calls) == 2


def test_anthropic_gives_up_after_two_invalid_outputs():
    llm = AnthropicLLM(model="m", client=StubAnthropic([{"x": 1}, {"x": 2}]))
    with pytest.raises(LLMError):
        llm.generate_structured(system="s", user="u", schema=RCAResult)


def test_openai_compat_parses_fenced_json():
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["messages"][0]["role"] == "system"
        content = "Sure!\n```json\n" + json.dumps(VALID) + "\n```"
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": content}}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 3},
            },
        )

    llm = OpenAICompatLLM(model="m", base_url="http://x/v1", transport=httpx.MockTransport(handler))
    out = llm.generate_structured(system="s", user="u", schema=RCAResult)
    assert out.recommended_action == "restart_workload"
    assert llm.calls[0].input_tokens == 5


def test_fake_llm_default_is_deterministic():
    llm = FakeLLM()
    user = "error_ratio=0.4500\np95_latency_s=0.2000\nrb-error-spike#1"
    out = llm.generate_structured(system="", user=user, schema=RCAResult)
    assert out.category == "error_rate_spike"
    assert out.runbook_citations == ["rb-error-spike#1"]


def test_factory_defaults_to_fake(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    assert isinstance(get_llm(), FakeLLM)


def test_factory_requires_model_and_key(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")
    monkeypatch.delenv("LLM_MODEL_RCA", raising=False)
    with pytest.raises(LLMError):
        get_llm("rca")
    monkeypatch.setenv("LLM_MODEL_RCA", "some-model")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(LLMError):
        get_llm("rca")
