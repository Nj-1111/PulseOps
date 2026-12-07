import json
from datetime import UTC, datetime

import httpx
import pytest

from pulseops_shared.queueing import InMemoryQueue
from worker.executor import (
    DryRunExecutor,
    KubernetesExecutor,
    build_executor,
    plan,
)
from worker.handler import poll_once, process_action_message, process_message
from worker.store import InMemoryStore

NOW = datetime(2026, 12, 7, 6, 0, 0, tzinfo=UTC)


def _result(action):
    return {
        "category": "bad_deployment",
        "confidence": 0.8,
        "summary": f"summary; action: {action}",
        "recommended_action": action,
        "approval_status": "pending",
        "citations": [],
        "evidence": [],
        "model": "fake",
        "input_tokens": 0,
        "output_tokens": 0,
    }


def _store():
    incident = {"id": "inc-1", "service_name": "demo-shop", "severity": "high", "status": "queued"}
    return InMemoryStore({"inc-1": incident})


class RecordingExecutor:
    def __init__(self, error=None):
        self.calls = []
        self.error = error

    def execute(self, action, service):
        self.calls.append((action, service))
        if self.error:
            raise self.error
        return "ok"


# ---- proposing -------------------------------------------------------------------------------


def test_investigation_proposes_but_never_executes():
    store = _store()
    executor = RecordingExecutor()
    process_message({"incident_id": "inc-1"}, store, lambda *_: _result("abort_rollout"))
    (action,) = store.actions.values()
    assert action["status"] == "pending_approval"
    assert action["action"] == "abort_rollout"
    assert executor.calls == []


@pytest.mark.parametrize("action", ["none", "scale_up", "rollback_recommendation"])
def test_non_executable_recommendations_create_no_proposal(action):
    store = _store()
    process_message({"incident_id": "inc-1"}, store, lambda *_: _result(action))
    assert store.actions == {}


def test_new_investigation_supersedes_open_proposal():
    store = _store()
    process_message({"incident_id": "inc-1"}, store, lambda *_: _result("restart_workload"))
    process_message(
        {"incident_id": "inc-1", "force": True}, store, lambda *_: _result("abort_rollout")
    )
    statuses = sorted(a["status"] for a in store.actions.values())
    assert statuses == ["pending_approval", "superseded"]


# ---- executing -------------------------------------------------------------------------------


def _proposed(store):
    process_message({"incident_id": "inc-1"}, store, lambda *_: _result("abort_rollout"))
    return next(iter(store.actions))


def test_unapproved_action_is_never_executed():
    store = _store()
    action_id = _proposed(store)
    executor = RecordingExecutor()
    assert process_action_message({"action_id": action_id}, store, executor) == "skipped"
    assert executor.calls == []


def test_approved_action_executes_exactly_once():
    store = _store()
    action_id = _proposed(store)
    store.actions[action_id]["status"] = "approved"
    executor = RecordingExecutor()
    assert process_action_message({"action_id": action_id}, store, executor) == "executed"
    # duplicate queue message (at-least-once delivery)
    assert process_action_message({"action_id": action_id}, store, executor) == "skipped"
    assert executor.calls == [("abort_rollout", "demo-shop")]
    assert store.actions[action_id]["status"] == "succeeded"
    assert [e for a, e in store.audit if a == action_id] == ["proposed", "executing", "succeeded"]


def test_failed_execution_is_recorded_and_not_retried():
    store = _store()
    action_id = _proposed(store)
    store.actions[action_id]["status"] = "approved"
    executor = RecordingExecutor(error=RuntimeError("boom"))
    assert process_action_message({"action_id": action_id}, store, executor) == "failed"
    assert store.actions[action_id]["status"] == "failed"
    assert "boom" in store.actions[action_id]["result"]
    assert process_action_message({"action_id": action_id}, store, executor) == "skipped"
    assert len(executor.calls) == 1


def test_action_message_without_id_is_poison():
    with pytest.raises(ValueError):
        process_action_message({}, _store(), RecordingExecutor())


def test_poll_once_routes_action_messages_to_the_executor():
    store = _store()
    action_id = _proposed(store)
    store.actions[action_id]["status"] = "approved"
    queue = InMemoryQueue()
    queue.publish({"type": "action.approved", "action_id": action_id})
    executor = RecordingExecutor()
    poll_once(queue, store, lambda *_: _result("none"), wait_s=0, executor=executor)
    assert executor.calls == [("abort_rollout", "demo-shop")]
    assert queue.depth() == 0


# ---- executor --------------------------------------------------------------------------------


def test_plan_abort_and_restart():
    path, body = plan("abort_rollout", "demo-shop", "pulseops", NOW)
    assert path == "/apis/argoproj.io/v1alpha1/namespaces/pulseops/rollouts/demo-shop"
    assert body == {"status": {"abort": True}}
    _, body = plan("restart_workload", "demo-shop", "pulseops", NOW)
    assert body == {"spec": {"restartAt": "2026-12-07T06:00:00Z"}}


@pytest.mark.parametrize("action", ["scale_up", "none", "delete_everything"])
def test_plan_refuses_unsupported_actions(action):
    with pytest.raises(ValueError):
        plan(action, "demo-shop", "pulseops")


@pytest.mark.parametrize("service", ["../secrets", "a b", "x/y", "", "a" * 65])
def test_plan_refuses_bad_service_names(service):
    with pytest.raises(ValueError):
        plan("abort_rollout", service, "pulseops")


def test_dry_run_touches_nothing():
    out = DryRunExecutor("pulseops").execute("abort_rollout", "demo-shop")
    assert out.startswith("[dry-run]") and "rollouts/demo-shop" in out


def _k8s(handler):
    return KubernetesExecutor(
        namespace="pulseops",
        token="t",
        transport=httpx.MockTransport(handler),
        now=lambda: NOW,
        base_url="https://k8s.test",
    )


def test_kubernetes_executor_patches_the_rollout():
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers.get("content-type")))
        if request.method == "GET":
            return httpx.Response(200, json={"status": {"phase": "Progressing"}})
        assert json.loads(request.content) == {"status": {"abort": True}}
        return httpx.Response(200, json={})

    out = _k8s(handler).execute("abort_rollout", "demo-shop")
    assert "phase before: Progressing" in out
    path = "/apis/argoproj.io/v1alpha1/namespaces/pulseops/rollouts/demo-shop"
    assert seen == [
        ("GET", path, None),
        ("PATCH", path, "application/merge-patch+json"),
    ]


def test_kubernetes_executor_missing_rollout_does_not_patch():
    methods = []

    def handler(request: httpx.Request) -> httpx.Response:
        methods.append(request.method)
        return httpx.Response(404, json={})

    with pytest.raises(LookupError):
        _k8s(handler).execute("abort_rollout", "demo-shop")
    assert methods == ["GET"]


def test_kubernetes_executor_forbidden_raises():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json={})
        return httpx.Response(403, json={})

    with pytest.raises(httpx.HTTPStatusError):
        _k8s(handler).execute("restart_workload", "demo-shop")


def test_build_executor_defaults_to_dry_run(monkeypatch):
    monkeypatch.delenv("REMEDIATION_MODE", raising=False)
    assert isinstance(build_executor(), DryRunExecutor)
