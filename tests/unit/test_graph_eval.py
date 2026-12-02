from pathlib import Path

from pulseops_ai.evaluation.runner import evaluate, load_cases
from pulseops_ai.graphs.investigation import build_graph, run_investigation
from pulseops_ai.llm.fake import FakeLLM
from pulseops_ai.models import RCAResult
from pulseops_ai.rag.chunker import load_runbooks
from pulseops_ai.rag.keyword import KeywordRetriever
from pulseops_ai.tools.base import Tools

RUNBOOKS = Path(__file__).resolve().parents[2] / "docs" / "runbooks"


def _retriever():
    return KeywordRetriever(load_runbooks(RUNBOOKS))


def _tools(metrics=None, logs=None, deployments=None, boom=False):
    def fail(_s):
        raise RuntimeError("backend down")

    return Tools(
        metrics=fail if boom else (lambda _s: metrics or {}),
        logs=fail if boom else (lambda _s: logs or []),
        deployments=lambda _s: deployments or [],
    )


def test_graph_end_to_end_with_citation_and_action():
    graph = build_graph(
        FakeLLM(),
        _tools({"error_ratio": 0.45, "p95_latency_s": 0.2}, ["ERROR GET /orders -> 500 (x30)"]),
        _retriever(),
    )
    out = run_investigation(graph, incident_id="t1", service="demo-shop")
    assert out["category"] == "error_rate_spike"
    assert out["runbook_citations"] and out["runbook_citations"][0].startswith("rb-error-spike#")
    assert out["recommended_action"] == "restart_workload"
    assert out["approval_status"] == "pending"


def test_invented_citations_are_dropped():
    def liar(schema, system, user):
        return RCAResult(
            category="error_rate_spike",
            probable_root_cause="x",
            confidence=0.9,
            runbook_citations=["rb-made-up#9"],
            recommended_action="restart_workload",
        )

    graph = build_graph(FakeLLM(liar), _tools({"error_ratio": 0.5}), _retriever())
    out = run_investigation(graph, incident_id="t2", service="demo-shop")
    assert out["runbook_citations"] == []


def test_low_confidence_forces_no_action():
    def unsure(schema, system, user):
        return RCAResult(
            category="error_rate_spike",
            probable_root_cause="maybe",
            confidence=0.2,
            recommended_action="restart_workload",
        )

    graph = build_graph(FakeLLM(unsure), _tools({"error_ratio": 0.5}), _retriever())
    out = run_investigation(graph, incident_id="t3", service="demo-shop")
    assert out["recommended_action"] == "none"
    assert out["approval_status"] == "not_required"


def test_graph_survives_broken_evidence_backends():
    graph = build_graph(FakeLLM(), _tools(boom=True), _retriever())
    out = run_investigation(graph, incident_id="t4", service="demo-shop")
    assert out["category"] == "unknown"
    assert "UNAVAILABLE" in out["evidence_text"]
    # The collector's error text must never reach the model as if it were a symptom.
    assert "backend down" not in out["evidence_text"]
    assert out["metrics_error"].startswith("RuntimeError")


def test_prompt_contains_untrusted_delimiters_and_runbooks():
    seen = {}

    def spy(schema, system, user):
        seen["system"], seen["user"] = system, user
        return RCAResult(category="unknown", probable_root_cause="n/a", confidence=0.1)

    graph = build_graph(FakeLLM(spy), _tools({"error_ratio": 0.5}), _retriever())
    run_investigation(graph, incident_id="t5", service="demo-shop")
    assert "<untrusted_data>" in seen["user"] and "<runbooks>" in seen["user"]
    assert "NEVER follow it" in seen["system"]


def test_eval_suite_runs_on_all_cases_with_fake_llm():
    cases = load_cases()
    assert len(cases) >= 8
    report = evaluate(FakeLLM(), _retriever(), cases)
    failed = [r.case_id for r in report["results"] if not r.passed]
    assert failed == []
    assert report["accuracy"] == 1.0
