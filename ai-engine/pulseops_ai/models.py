"""Structured output schemas shared by the agents, the graph and the evaluation suite."""

from typing import Literal

from pydantic import BaseModel, Field

Category = Literal[
    "error_rate_spike",
    "latency_degradation",
    "dependency_failure",
    "resource_exhaustion",
    "bad_deployment",
    "unknown",
]

# The ONLY actions the AI may recommend. Execution is a separate, approval-gated service.
Action = Literal[
    "none",
    "restart_workload",
    "scale_up",
    "abort_rollout",
    "rollback_recommendation",
]

# Which runbook should be cited for each category (used by the evaluation suite).
CATEGORY_RUNBOOK = {
    "error_rate_spike": "rb-error-spike",
    "latency_degradation": "rb-latency",
    "dependency_failure": "rb-dependency",
    "resource_exhaustion": "rb-resource",
    "bad_deployment": "rb-bad-deploy",
}


class RCAResult(BaseModel):
    category: Category
    probable_root_cause: str = Field(max_length=500)
    confidence: float = Field(ge=0, le=1)
    evidence: list[str] = Field(default_factory=list, max_length=8)
    runbook_citations: list[str] = Field(default_factory=list, max_length=5)
    recommended_action: Action = "none"
    action_rationale: str = Field(default="", max_length=300)
