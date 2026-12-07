"""Message handling: idempotent processing, retry with backoff, DLQ via the queue."""

import logging
from collections.abc import Callable

from pulseops_shared.queueing import Queue

from .executor import SUPPORTED_ACTIONS, Executor
from .store import Store

log = logging.getLogger("worker")

Investigate = Callable[[str, str, str], dict]  # (incident_id, service, severity) -> result


def backoff_delay(receive_count: int) -> float:
    """10s, 20s, 40s, ... capped at 5 minutes."""
    return float(min(10 * 2 ** max(receive_count - 1, 0), 300))


def process_message(body: dict, store: Store, investigate: Investigate) -> str:
    incident_id = body.get("incident_id") if isinstance(body, dict) else None
    if not incident_id:
        raise ValueError("message has no incident_id")  # poison: retried, then lands in the DLQ

    incident = store.get_incident(incident_id)
    if incident is None:
        raise LookupError(f"unknown incident {incident_id}")

    # At-least-once delivery means duplicates happen. A finished investigation is not redone
    # unless someone explicitly asked for it (force=True).
    if not body.get("force") and store.has_successful_run(incident_id):
        return "skipped"

    store.mark_investigating(incident_id)
    run_id = store.start_run(incident_id)
    try:
        result = investigate(incident_id, incident["service_name"], incident["severity"])
    except Exception as exc:
        store.fail_run(run_id, f"{type(exc).__name__}: {exc}"[:2000])
        raise
    store.finish_run(run_id, result)
    store.complete_incident(incident_id, result["summary"])
    # The AI only PROPOSES. This creates a 'pending_approval' row; a human must approve it.
    if result.get("recommended_action") in SUPPORTED_ACTIONS:
        store.propose_action(incident_id, run_id, result["recommended_action"])
    return "done"


def process_action_message(body: dict, store: Store, executor: Executor) -> str:
    """Run one approved action, at most once.

    claim_action() flips approved -> executing atomically, so a duplicate message gets None and
    does nothing. A failed execution is recorded as 'failed' and NOT retried: repeating a
    side effect automatically is worse than asking a human to look.
    """
    action_id = body.get("action_id") if isinstance(body, dict) else None
    if not action_id:
        raise ValueError("message has no action_id")
    claimed = store.claim_action(action_id)
    if claimed is None:
        return "skipped"
    try:
        detail = executor.execute(claimed["action"], claimed["service_name"])
    except Exception as exc:
        log.exception("action %s failed", action_id)
        store.finish_action(action_id, "failed", f"{type(exc).__name__}: {exc}"[:2000])
        return "failed"
    store.finish_action(action_id, "succeeded", detail)
    return "executed"


def poll_once(
    queue: Queue,
    store: Store,
    investigate: Investigate,
    wait_s: int = 10,
    executor: Executor | None = None,
) -> int:
    handled = 0
    for msg in queue.receive(max_messages=1, wait_s=wait_s):
        handled += 1
        try:
            if isinstance(msg.body, dict) and msg.body.get("type") == "action.approved":
                if executor is None:
                    raise RuntimeError("no executor configured")
                outcome = process_action_message(msg.body, store, executor)
            else:
                outcome = process_message(msg.body, store, investigate)
        except Exception:
            log.exception("message %s failed (attempt %s)", msg.id, msg.receive_count)
            queue.nack(msg, backoff_delay(msg.receive_count))  # retry later; DLQ after N tries
        else:
            queue.delete(msg)  # only after success
            log.info("message %s -> %s", msg.id, outcome)
    return handled
