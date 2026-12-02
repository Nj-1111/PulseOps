import pytest

from pulseops_shared.queueing import InMemoryQueue
from worker.handler import backoff_delay, poll_once, process_message
from worker.store import InMemoryStore

RESULT = {
    "category": "error_rate_spike",
    "confidence": 0.7,
    "summary": "[error_rate_spike] 5xx ratio is high (confidence 0.70); action: restart_workload",
    "recommended_action": "restart_workload",
    "approval_status": "pending",
    "citations": ["rb-error-spike#1"],
    "evidence": ["5xx ratio is high"],
    "model": "fake",
    "input_tokens": 0,
    "output_tokens": 0,
}


def _store(status="queued"):
    return InMemoryStore(
        {
            "inc-1": {
                "id": "inc-1",
                "service_name": "demo-shop",
                "severity": "high",
                "status": status,
            }
        }
    )


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def test_success_stores_run_and_completes_incident():
    store = _store()
    calls = []

    def investigate(i, s, sev):
        calls.append((i, s, sev))
        return RESULT

    assert process_message({"incident_id": "inc-1"}, store, investigate) == "done"
    assert calls == [("inc-1", "demo-shop", "high")]
    assert store.incidents["inc-1"]["status"] == "investigated"
    assert store.incidents["inc-1"]["summary"] == RESULT["summary"]
    (run,) = store.runs.values()
    assert run["status"] == "succeeded" and run["category"] == "error_rate_spike"


def test_duplicate_message_is_skipped_but_force_reruns():
    store = _store()
    count = {"n": 0}

    def investigate(*_):
        count["n"] += 1
        return RESULT

    process_message({"incident_id": "inc-1"}, store, investigate)
    assert process_message({"incident_id": "inc-1"}, store, investigate) == "skipped"
    assert count["n"] == 1
    assert process_message({"incident_id": "inc-1", "force": True}, store, investigate) == "done"
    assert count["n"] == 2


def test_failure_marks_run_failed_and_reraises():
    store = _store()

    def boom(*_):
        raise RuntimeError("llm down")

    with pytest.raises(RuntimeError):
        process_message({"incident_id": "inc-1"}, store, boom)
    (run,) = store.runs.values()
    assert run["status"] == "failed" and "llm down" in run["error"]
    assert store.incidents["inc-1"]["status"] == "investigating"


def test_resolved_incident_is_not_reopened():
    store = _store(status="resolved")
    process_message({"incident_id": "inc-1"}, store, lambda *_: RESULT)
    assert store.incidents["inc-1"]["status"] == "resolved"


@pytest.mark.parametrize(
    "body", [{}, {"incident_id": ""}, {"_raw": "garbage"}, {"incident_id": "nope"}]
)
def test_bad_messages_raise(body):
    with pytest.raises((ValueError, LookupError)):
        process_message(body, _store(), lambda *_: RESULT)


def test_backoff_grows_and_is_capped():
    assert [backoff_delay(n) for n in (1, 2, 3)] == [10.0, 20.0, 40.0]
    assert backoff_delay(50) == 300.0


def test_poll_deletes_on_success():
    queue, store = InMemoryQueue(), _store()
    queue.publish({"incident_id": "inc-1"})
    assert poll_once(queue, store, lambda *_: RESULT, wait_s=0) == 1
    assert queue.depth() == 0


def test_persistent_failure_retries_then_dead_letters():
    clock = Clock()
    queue = InMemoryQueue(max_receive=3, visibility_timeout=5, clock=clock)
    store = _store()
    attempts = {"n": 0}

    def always_fails(*_):
        attempts["n"] += 1
        raise RuntimeError("nope")

    queue.publish({"incident_id": "inc-1"})
    for _ in range(6):
        poll_once(queue, store, always_fails, wait_s=0)
        clock.t += 1000  # let every backoff / visibility timeout expire
    assert attempts["n"] == 3  # exactly max_receive attempts
    assert len(queue.dlq) == 1 and queue.depth() == 0
