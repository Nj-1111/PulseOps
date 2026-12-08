"""Approval flow against the real database. Skipped if Postgres/migrations are not available."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, text

from app import ratelimit
from app.db import SessionLocal, engine
from app.deps import get_queue
from app.main import app
from app.models import Incident
from pulseops_shared.queueing import InMemoryQueue
from worker.store import SqlStore


def _db_available() -> bool:
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1 FROM remediation_actions LIMIT 1"))
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _db_available(), reason="Postgres/migrations not available")

OPERATOR = {"X-Operator-Token": "dev-operator"}
client = TestClient(app)


class BrokenQueue:
    def publish(self, body):
        raise RuntimeError("queue down")


@pytest.fixture(autouse=True)
def _no_rate_limit_carryover():
    ratelimit.actions_limiter.reset()  # these tests approve/reject many times from one "client"
    yield
    ratelimit.actions_limiter.reset()


@pytest.fixture()
def queue():
    q = InMemoryQueue()
    app.dependency_overrides[get_queue] = lambda: q
    yield q
    app.dependency_overrides.clear()


@pytest.fixture()
def proposal():
    """An incident with one investigation run and one pending proposal (abort_rollout)."""
    store = SqlStore(engine)
    fingerprint = f"test-{uuid.uuid4()}"
    incident_id = client.post(
        "/incidents",
        json={"fingerprint": fingerprint, "service_name": "demo-shop", "title": "t"},
    ).json()["id"]
    run_id = store.start_run(incident_id)
    action_id = store.propose_action(incident_id, run_id, "abort_rollout")
    yield {"store": store, "incident_id": incident_id, "run_id": run_id, "action_id": action_id}
    with SessionLocal() as db:
        db.execute(delete(Incident).where(Incident.fingerprint == fingerprint))
        db.commit()


def _decide(path, action_id, token=OPERATOR, operator="neel"):
    return client.post(
        f"/actions/{action_id}/{path}", json={"operator": operator, "note": "ok"}, headers=token
    )


def _status(incident_id):
    return client.get(f"/incidents/{incident_id}/actions").json()[0]["status"]


def test_proposal_is_pending_and_listed(proposal):
    (action,) = client.get(f"/incidents/{proposal['incident_id']}/actions").json()
    assert action["status"] == "pending_approval"
    assert action["action"] == "abort_rollout"


def test_approve_needs_the_operator_token(proposal, queue):
    assert _decide("approve", proposal["action_id"], token={}).status_code == 401
    wrong = {"X-Operator-Token": "x"}
    assert _decide("approve", proposal["action_id"], token=wrong).status_code == 401
    assert _status(proposal["incident_id"]) == "pending_approval"
    assert queue.depth() == 0


def test_approve_queues_execution_and_writes_audit(proposal, queue):
    r = _decide("approve", proposal["action_id"])
    assert r.status_code == 200 and r.json()["status"] == "approved"
    assert r.json()["decided_by"] == "neel"
    (msg,) = queue.receive(max_messages=1, wait_s=0)
    assert msg.body == {"type": "action.approved", "action_id": proposal["action_id"]}
    events = client.get(f"/incidents/{proposal['incident_id']}/audit").json()
    assert [(e["actor"], e["event"]) for e in events] == [
        ("worker", "proposed"),
        ("neel", "approved"),
    ]


def test_second_decision_is_refused(proposal, queue):
    assert _decide("approve", proposal["action_id"]).status_code == 200
    assert _decide("approve", proposal["action_id"]).status_code == 409
    assert _decide("reject", proposal["action_id"]).status_code == 409
    assert queue.depth() == 1  # published once, not twice


def test_reject_queues_nothing(proposal, queue):
    r = _decide("reject", proposal["action_id"])
    assert r.status_code == 200 and r.json()["status"] == "rejected"
    assert queue.depth() == 0
    assert proposal["store"].claim_action(proposal["action_id"]) is None  # can never run


def test_worker_claim_is_exactly_once(proposal, queue):
    store = proposal["store"]
    assert store.claim_action(proposal["action_id"]) is None  # not approved yet
    _decide("approve", proposal["action_id"])
    claimed = store.claim_action(proposal["action_id"])
    assert claimed["action"] == "abort_rollout" and claimed["service_name"] == "demo-shop"
    assert store.claim_action(proposal["action_id"]) is None  # duplicate delivery
    store.finish_action(proposal["action_id"], "succeeded", "patched")
    (action,) = client.get(f"/incidents/{proposal['incident_id']}/actions").json()
    assert action["status"] == "succeeded" and action["result"] == "patched"
    events = [e["event"] for e in client.get(f"/incidents/{proposal['incident_id']}/audit").json()]
    assert events == ["proposed", "approved", "executing", "succeeded"]


def test_expired_proposal_cannot_be_approved(proposal, queue):
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE remediation_actions SET expires_at = now() - interval '1 minute'")
        )
    assert _decide("approve", proposal["action_id"]).status_code == 409
    assert _status(proposal["incident_id"]) == "expired"
    assert queue.depth() == 0


def test_resolved_incident_cannot_be_acted_on(proposal, queue):
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE incidents SET status = 'resolved' WHERE id = CAST(:i AS uuid)"),
            {"i": proposal["incident_id"]},
        )
    assert _decide("approve", proposal["action_id"]).status_code == 409
    assert queue.depth() == 0


def test_new_proposal_supersedes_the_old_one(proposal, queue):
    new_run = proposal["store"].start_run(proposal["incident_id"])
    proposal["store"].propose_action(proposal["incident_id"], new_run, "restart_workload")
    assert _decide("approve", proposal["action_id"]).status_code == 409
    statuses = sorted(
        a["status"] for a in client.get(f"/incidents/{proposal['incident_id']}/actions").json()
    )
    assert statuses == ["pending_approval", "superseded"]


def test_queue_failure_puts_the_proposal_back(proposal):
    app.dependency_overrides[get_queue] = lambda: BrokenQueue()
    try:
        assert _decide("approve", proposal["action_id"]).status_code == 503
    finally:
        app.dependency_overrides.clear()
    assert _status(proposal["incident_id"]) == "pending_approval"
    assert proposal["store"].claim_action(proposal["action_id"]) is None


def test_unknown_action_is_404(queue):
    assert _decide("approve", uuid.uuid4()).status_code == 404
