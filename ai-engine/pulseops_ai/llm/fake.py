"""Free, deterministic stand-in for a real model. Used by tests and by `LLM_PROVIDER=fake`.

The default responder is a tiny rule-based heuristic over the prompt text. It exists to test
the plumbing (graph, validation, citations, evaluation), NOT to judge real model quality.
"""

import re
from collections.abc import Callable
from typing import Any

from pydantic import BaseModel

from ..models import CATEGORY_RUNBOOK, RCAResult
from .base import CallRecord, T

Responder = Callable[[type[BaseModel], str, str], Any]

_DEPENDENCY = ("connection refused", "connection pool", "timeout connecting", "could not connect")
_RESOURCE = ("oomkilled", "out of memory", "cpu throttl", "memory limit")


def _number(pattern: str, text: str) -> float | None:
    m = re.search(pattern, text)
    return float(m.group(1)) if m else None


def _cited(user: str, runbook_id: str) -> list[str]:
    """Pick a retrieved chunk id belonging to the wanted runbook (ids look like 'rb-x#2')."""
    found = re.findall(rf"{re.escape(runbook_id)}#\d+", user)
    return found[:1]


def default_responder(schema: type[BaseModel], system: str, user: str) -> Any:
    if schema is not RCAResult:
        raise NotImplementedError(f"FakeLLM has no default for {schema.__name__}")
    low = user.lower()
    err = _number(r"error_ratio=([0-9.]+)", user) or 0.0
    p95 = _number(r"p95_latency_s=([0-9.]+)", user) or 0.0
    recent_deploy = bool(re.search(r"deployed_minutes_ago.{0,6}\b([0-9]|[12][0-9]|30)\b", low))

    if any(k in low for k in _DEPENDENCY):
        cat, action, conf, why = "dependency_failure", "none", 0.8, "Dependency errors in logs"
    elif any(k in low for k in _RESOURCE):
        cat, action, conf, why = "resource_exhaustion", "scale_up", 0.75, "Resource limit signals"
    elif recent_deploy and (err >= 0.05 or p95 >= 0.5):
        cat, action, conf, why = "bad_deployment", "abort_rollout", 0.8, "Failure follows a deploy"
    elif err >= 0.05:
        cat, action, conf, why = "error_rate_spike", "restart_workload", 0.7, "5xx ratio is high"
    elif p95 >= 0.5:
        cat, action, conf, why = "latency_degradation", "scale_up", 0.7, "P95 latency is high"
    else:
        return RCAResult(
            category="unknown",
            probable_root_cause="No clear anomaly in the evidence.",
            confidence=0.3,
        )
    return RCAResult(
        category=cat,
        probable_root_cause=why,
        confidence=conf,
        evidence=[why],
        runbook_citations=_cited(user, CATEGORY_RUNBOOK[cat]),
        recommended_action=action,
        action_rationale=why,
    )


class FakeLLM:
    def __init__(self, responder: Responder | None = None):
        self.responder = responder or default_responder
        self.calls: list[CallRecord] = []

    def generate_structured(
        self, *, system: str, user: str, schema: type[T], max_tokens: int = 800
    ) -> T:
        out = self.responder(schema, system, user)
        self.calls.append(CallRecord("fake", 0, 0, 0.0))
        return schema.model_validate(out.model_dump() if isinstance(out, BaseModel) else out)
