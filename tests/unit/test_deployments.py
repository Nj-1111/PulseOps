from datetime import UTC, datetime

import httpx
import pytest

from pulseops_ai.tools.deployments import KubernetesRolloutHistory, build_deployment_source

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=UTC)


def _rs(revision: str, pod_hash: str, created: str, image: str = "pulseops-demo:0.1.0") -> dict:
    return {
        "metadata": {
            "annotations": {"rollout.argoproj.io/revision": revision},
            "labels": {"rollouts-pod-template-hash": pod_hash},
            "creationTimestamp": created,
        },
        "spec": {"template": {"spec": {"containers": [{"image": image}]}}},
    }


def _run(name: str, phase: str) -> dict:
    return {"metadata": {"name": name}, "status": {"phase": phase}}


def _client(rollout_status: dict | None, rss: list, runs: list) -> KubernetesRolloutHistory:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        assert request.headers["authorization"] == "Bearer t"
        if path.endswith("/rollouts/demo-shop"):
            if rollout_status is None:
                return httpx.Response(404, json={})
            return httpx.Response(200, json={"status": rollout_status})
        if path.endswith("/replicasets"):
            assert request.url.params["labelSelector"] == "app=demo-shop"
            return httpx.Response(200, json={"items": rss})
        if path.endswith("/analysisruns"):
            return httpx.Response(200, json={"items": runs})
        return httpx.Response(500)

    return KubernetesRolloutHistory(
        namespace="pulseops",
        token="t",
        transport=httpx.MockTransport(handler),
        now=lambda: NOW,
    )


def test_aborted_canary_is_reported_with_failed_analysis():
    rss = [
        _rs("2", "aaa", "2026-12-04T10:00:00Z"),
        _rs("3", "bbb", "2026-12-04T11:48:00Z", "pulseops-demo:0.2.0"),
    ]
    runs = [_run("demo-shop-aaa-2-1", "Successful"), _run("demo-shop-bbb-3-1", "Failed")]
    out = _client({"phase": "Degraded", "abort": True}, rss, runs).fetch("demo-shop")
    assert out[0] == {
        "version": "revision 3 (pulseops-demo:0.2.0)",
        "deployed_minutes_ago": 12,
        "author": "argo-rollouts",
        "analysis": "Failed",
        "rollout_status": "Degraded (aborted)",
    }
    assert out[1]["analysis"] == "Successful"
    assert "rollout_status" not in out[1]  # only the newest revision carries the rollout status


def test_replicasets_without_revision_are_ignored_and_limit_applies():
    rss = [_rs(str(i), f"h{i}", "2026-12-04T11:00:00Z") for i in range(1, 8)]
    rss.append({"metadata": {"creationTimestamp": "2026-12-04T11:00:00Z"}, "spec": {}})
    out = _client({"phase": "Healthy"}, rss, []).fetch("demo-shop")
    assert [e["version"].split()[1] for e in out] == ["7", "6", "5", "4", "3"]
    assert out[0]["analysis"] == "none" and out[0]["rollout_status"] == "Healthy"


def test_service_without_rollout_returns_empty():
    assert _client(None, [], []).fetch("demo-shop") == []


@pytest.mark.parametrize("bad", ['x"} or 1', "a b", "", "x" * 100])
def test_invalid_service_name_rejected(bad):
    with pytest.raises(ValueError):
        _client({"phase": "Healthy"}, [], []).fetch(bad)


def test_default_source_is_empty(monkeypatch):
    monkeypatch.delenv("DEPLOYMENTS_SOURCE", raising=False)
    assert build_deployment_source()("demo-shop") == []
