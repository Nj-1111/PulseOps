"""Command line entry points.

  python -m pulseops_ai.cli ingest
  python -m pulseops_ai.cli investigate --service demo-shop
  python -m pulseops_ai.cli eval [--min-accuracy 0.8]

Run from the ai-engine/ directory (the Makefile targets do this).
"""

import argparse
import json
import os
import sys
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
RUNBOOK_DIR = REPO_ROOT / "docs" / "runbooks"
DEFAULT_DB = "postgresql+psycopg://pulseops:pulseops@localhost:5432/pulseops"


def load_env_file() -> None:
    """Tiny .env loader so you don't have to `source .env` (existing env vars win)."""
    path = REPO_ROOT / ".env"
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            if value.strip():
                os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def _engine():
    from sqlalchemy import create_engine

    return create_engine(os.getenv("DATABASE_URL", DEFAULT_DB))


def _retriever(kind: str):
    from .rag.chunker import load_runbooks

    if kind == "pgvector":
        from .rag.embedder import FastEmbedder
        from .rag.pgvector_store import PgVectorRetriever

        return PgVectorRetriever(_engine(), FastEmbedder())
    from .rag.keyword import KeywordRetriever

    return KeywordRetriever(load_runbooks(RUNBOOK_DIR))


def cmd_ingest(_args) -> int:
    from .rag.chunker import load_runbooks
    from .rag.embedder import FastEmbedder
    from .rag.pgvector_store import ingest_chunks

    chunks = load_runbooks(RUNBOOK_DIR)
    n = ingest_chunks(_engine(), chunks, FastEmbedder())
    print(f"ingested {n} chunks from {RUNBOOK_DIR}")
    return 0


def cmd_investigate(args) -> int:
    from .graphs.investigation import build_graph, run_investigation
    from .llm import get_llm
    from .llm.base import total_tokens
    from .tools.base import Tools
    from .tools.deployments import build_deployment_source
    from .tools.logs import DemoLogSource, LokiClient
    from .tools.prometheus import PrometheusClient

    prom = PrometheusClient(os.getenv("PROMETHEUS_URL", "http://localhost:9090"))
    loki_url = os.getenv("LOKI_URL")
    demo_logs_url = os.getenv("DEMO_LOGS_URL", "http://localhost:8001/admin/logs")
    log_source = LokiClient(loki_url) if loki_url else DemoLogSource(demo_logs_url)
    tools = Tools(
        metrics=prom.service_metrics,
        logs=log_source.fetch,
        deployments=build_deployment_source(),
    )

    llm = get_llm("rca")
    graph = build_graph(llm, tools, _retriever(args.retriever))
    incident_id = args.incident_id or f"cli-{uuid.uuid4().hex[:8]}"
    out = run_investigation(graph, incident_id=incident_id, service=args.service)

    keys = [
        "incident_id",
        "category",
        "probable_root_cause",
        "confidence_score",
        "evidence_points",
        "runbook_citations",
        "recommended_action",
        "approval_status",
        "investigation_summary",
    ]
    print(json.dumps({k: out.get(k) for k in keys}, indent=2))
    print("metrics:", json.dumps(out.get("metrics_evidence")))
    print("llm usage:", total_tokens(llm.calls))
    return 0


def cmd_eval(args) -> int:
    from .evaluation.runner import evaluate
    from .llm import get_llm

    llm = get_llm("rca")
    report = evaluate(llm, _retriever(args.retriever))
    for r in report["results"]:
        mark = "PASS" if r.passed else "FAIL"
        print(
            f"{mark} {r.case_id:<22} got={r.got_category:<20} conf={r.got_confidence:.2f} "
            f"cat={r.category_ok} cite={r.citation_ok} safe={r.safe_ok}"
        )
    print(
        f"\naccuracy={report['accuracy']:.0%} category={report['category_accuracy']:.0%} "
        f"citations={report['citation_accuracy']:.0%} usage={report['usage']}"
    )
    return 0 if report["accuracy"] >= args.min_accuracy else 1


def main(argv: list[str] | None = None) -> int:
    load_env_file()
    parser = argparse.ArgumentParser(prog="pulseops_ai")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("ingest", help="embed runbooks into pgvector")

    inv = sub.add_parser("investigate", help="investigate a service using live Prometheus")
    inv.add_argument("--service", default="demo-shop")
    inv.add_argument("--retriever", choices=["keyword", "pgvector"], default="keyword")
    inv.add_argument("--incident-id")

    ev = sub.add_parser("eval", help="score the graph on the synthetic incident set")
    ev.add_argument("--retriever", choices=["keyword", "pgvector"], default="keyword")
    ev.add_argument("--min-accuracy", type=float, default=0.0)

    args = parser.parse_args(argv)
    return {"ingest": cmd_ingest, "investigate": cmd_investigate, "eval": cmd_eval}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
