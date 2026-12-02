"""LangGraph investigation workflow.

START -> supervisor -> [metrics | logs | deployments] (parallel, read-only)
      -> correlate -> retrieve (runbooks) -> rca (LLM) -> finalize -> END
"""

from langgraph.graph import END, START, StateGraph

from ..llm.base import LLMClient
from ..models import RCAResult
from ..prompts.rca import SYSTEM, build_user_prompt
from ..rag.types import Retriever
from ..tools.base import Tools
from .state import IncidentState

MIN_CONFIDENCE_FOR_ACTION = 0.5


def _safe(fn, *args, default):
    """Evidence collection must degrade gracefully, never crash the investigation."""
    try:
        return fn(*args)
    except Exception as exc:
        return default(f"{type(exc).__name__}: {exc}")


def _fmt(value) -> str:
    return "n/a" if value is None else f"{value:.4f}"


def build_graph(llm: LLMClient, tools: Tools, retriever: Retriever, checkpointer=None):
    def supervisor(state: IncidentState) -> dict:
        return {"plan": ["metrics", "logs", "deployments"], "approval_status": "not_required"}

    # A failing evidence SOURCE is not evidence about the monitored service. Collector errors are
    # kept in separate *_error keys and shown to the model only as "UNAVAILABLE", never as text it
    # could misread as a symptom (e.g. "connection refused" from a dead Prometheus).
    def collect_metrics(state: IncidentState) -> dict:
        try:
            return {"metrics_evidence": tools.metrics(state["service_name"])}
        except Exception as exc:
            return {"metrics_evidence": {}, "metrics_error": f"{type(exc).__name__}: {exc}"}

    def collect_logs(state: IncidentState) -> dict:
        try:
            return {"log_evidence": tools.logs(state["service_name"])}
        except Exception as exc:
            return {"log_evidence": [], "logs_error": f"{type(exc).__name__}: {exc}"}

    def collect_deployments(state: IncidentState) -> dict:
        try:
            return {"deployment_history": tools.deployments(state["service_name"])}
        except Exception as exc:
            return {"deployment_history": [], "deployments_error": f"{type(exc).__name__}: {exc}"}

    def correlate(state: IncidentState) -> dict:
        unavailable = "UNAVAILABLE (collector failed; this says nothing about the service)"
        lines = ["METRICS:"]
        if state.get("metrics_error"):
            lines.append(unavailable)
        for name, value in state.get("metrics_evidence", {}).items():
            lines.append(f"{name}={_fmt(value)}")
        lines.append("LOGS:")
        if state.get("logs_error"):
            lines.append(unavailable)
        lines += [f"- {entry}" for entry in state.get("log_evidence", [])[:15]]
        lines.append("DEPLOYMENTS:")
        if state.get("deployments_error"):
            lines.append(unavailable)
        lines += [f"- {entry}" for entry in state.get("deployment_history", [])[:5]]
        return {"evidence_text": "\n".join(lines)[:6000]}  # hard cap on prompt size

    def retrieve(state: IncidentState) -> dict:
        metrics = state.get("metrics_evidence", {})
        terms = [state["service_name"]]
        if (metrics.get("error_ratio") or 0) >= 0.05:
            terms.append("elevated 5xx error rate errors")
        if (metrics.get("p95_latency_s") or 0) >= 0.5:
            terms.append("high latency slow requests p95")
        if state.get("deployment_history"):
            # A recent release is the strongest signal, so give it extra weight in the query.
            terms.append("bad deployment release rollback abort rollout new version " * 2)
        terms += [str(entry) for entry in state.get("log_evidence", [])[:3]]
        chunks = _safe(retriever.search, " ".join(terms), 3, default=lambda e: [])
        return {
            "retrieved_chunks": [{"id": c.id, "heading": c.heading, "text": c.text} for c in chunks]
        }

    def rca(state: IncidentState) -> dict:
        user = build_user_prompt(
            state["service_name"],
            state.get("severity", "medium"),
            state["evidence_text"],
            state.get("retrieved_chunks", []),
        )
        result = llm.generate_structured(system=SYSTEM, user=user, schema=RCAResult)
        return {"rca_result": result.model_dump()}  # consumed by finalize

    def finalize(state: IncidentState) -> dict:
        raw = state["rca_result"]
        allowed_ids = {c["id"] for c in state.get("retrieved_chunks", [])}
        citations = [c for c in raw["runbook_citations"] if c in allowed_ids]  # drop invented ids
        action = raw["recommended_action"]
        if raw["confidence"] < MIN_CONFIDENCE_FOR_ACTION or raw["category"] == "unknown":
            action = "none"
        summary = (
            f"[{raw['category']}] {raw['probable_root_cause']} "
            f"(confidence {raw['confidence']:.2f}); action: {action}"
        )
        return {
            "category": raw["category"],
            "probable_root_cause": raw["probable_root_cause"],
            "confidence_score": raw["confidence"],
            "evidence_points": raw["evidence"],
            "runbook_citations": citations,
            "recommended_action": action,
            "approval_status": "pending" if action != "none" else "not_required",
            "investigation_summary": summary,
        }

    g = StateGraph(IncidentState)
    g.add_node("supervisor", supervisor)
    g.add_node("metrics", collect_metrics)
    g.add_node("logs", collect_logs)
    g.add_node("deployments", collect_deployments)
    g.add_node("correlate", correlate)
    g.add_node("retrieve", retrieve)
    g.add_node("rca", rca)
    g.add_node("finalize", finalize)

    g.add_edge(START, "supervisor")
    for node in ("metrics", "logs", "deployments"):
        g.add_edge("supervisor", node)
    g.add_edge(["metrics", "logs", "deployments"], "correlate")
    g.add_edge("correlate", "retrieve")
    g.add_edge("retrieve", "rca")
    g.add_edge("rca", "finalize")
    g.add_edge("finalize", END)
    return g.compile(checkpointer=checkpointer)


def run_investigation(graph, *, incident_id: str, service: str, severity: str = "medium") -> dict:
    state: IncidentState = {
        "incident_id": incident_id,
        "service_name": service,
        "severity": severity,
        "alerts": [],
    }
    return graph.invoke(state, config={"configurable": {"thread_id": incident_id}})
