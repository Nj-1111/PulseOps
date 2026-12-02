"""The only LLM interface the agents may use. Vendors live behind it."""

from dataclasses import dataclass
from typing import Protocol, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """The model could not produce a valid structured answer."""


@dataclass
class CallRecord:
    """One model call. Feeds the 'AI operations' dashboard later."""

    model: str
    input_tokens: int
    output_tokens: int
    latency_s: float


class LLMClient(Protocol):
    calls: list[CallRecord]

    def generate_structured(
        self, *, system: str, user: str, schema: type[T], max_tokens: int = 800
    ) -> T: ...


def total_tokens(calls: list[CallRecord]) -> dict[str, int]:
    return {
        "calls": len(calls),
        "input_tokens": sum(c.input_tokens for c in calls),
        "output_tokens": sum(c.output_tokens for c in calls),
    }
