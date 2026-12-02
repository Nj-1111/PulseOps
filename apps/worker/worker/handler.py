"""Message handling: idempotent processing, retry with backoff, DLQ via the queue."""

import logging
from collections.abc import Callable

from pulseops_shared.queueing import Queue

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
    return "done"


def poll_once(queue: Queue, store: Store, investigate: Investigate, wait_s: int = 10) -> int:
    handled = 0
    for msg in queue.receive(max_messages=1, wait_s=wait_s):
        handled += 1
        try:
            outcome = process_message(msg.body, store, investigate)
        except Exception:
            log.exception("message %s failed (attempt %s)", msg.id, msg.receive_count)
            queue.nack(msg, backoff_delay(msg.receive_count))  # retry later; DLQ after N tries
        else:
            queue.delete(msg)  # only after success
            log.info("message %s -> %s", msg.id, outcome)
    return handled
