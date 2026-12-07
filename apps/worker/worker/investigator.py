"""Wires the Phase 2 AI engine (LangGraph) into the worker."""

import os
from pathlib import Path

from sqlalchemy import Engine

REPO_ROOT = Path(__file__).resolve().parents[3]


def _build_retriever(engine: Engine):
    if os.getenv("RETRIEVER", "keyword") == "pgvector":
        from pulseops_ai.rag.embedder import FastEmbedder
        from pulseops_ai.rag.pgvector_store import PgVectorRetriever

        return PgVectorRetriever(engine, FastEmbedder())

    from pulseops_ai.rag.chunker import load_runbooks
    from pulseops_ai.rag.keyword import KeywordRetriever

    runbooks = Path(os.getenv("RUNBOOK_DIR", REPO_ROOT / "docs" / "runbooks"))
    return KeywordRetriever(load_runbooks(runbooks))


def make_investigator(engine: Engine):
    from pulseops_ai.graphs.investigation import build_graph, run_investigation
    from pulseops_ai.llm import get_llm
    from pulseops_ai.llm.base import total_tokens
    from pulseops_ai.tools.base import Tools
    from pulseops_ai.tools.deployments import build_deployment_source
    from pulseops_ai.tools.logs import DemoLogSource, LokiClient
    from pulseops_ai.tools.prometheus import PrometheusClient

    prom = PrometheusClient(os.getenv("PROMETHEUS_URL", "http://localhost:9090"))
    loki_url = os.getenv("LOKI_URL")
    demo_logs_url = os.getenv("DEMO_LOGS_URL", "http://localhost:8001/admin/logs")
    log_source = LokiClient(loki_url) if loki_url else DemoLogSource(demo_logs_url)
    tools = Tools(
        metrics=prom.service_metrics,
        logs=log_source.fetch,
        deployments=build_deployment_source(),  # kubernetes -> Argo Rollouts history
    )
    retriever = _build_retriever(engine)

    def investigate(incident_id: str, service: str, severity: str) -> dict:
        llm = get_llm("rca")
        graph = build_graph(llm, tools, retriever)
        out = run_investigation(graph, incident_id=incident_id, service=service, severity=severity)
        usage = total_tokens(llm.calls)
        return {
            "category": out["category"],
            "confidence": out["confidence_score"],
            "summary": out["investigation_summary"],
            "recommended_action": out["recommended_action"],
            "approval_status": out["approval_status"],
            "citations": out["runbook_citations"],
            "evidence": out["evidence_points"],
            "model": getattr(llm, "model", "fake"),
            "input_tokens": usage["input_tokens"],
            "output_tokens": usage["output_tokens"],
        }

    return investigate
