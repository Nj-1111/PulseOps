"""Needs `make up` and `make migrate` (Postgres with all migrations). Skipped otherwise."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, text

from app.db import SessionLocal, engine
from app.deps import get_queue
from app.main import app
from app.models import Incident
from pulseops_shared.queueing import InMemoryQueue
from worker.handler import process_message
from worker.store import SqlStore


def _db_ready() -> bool:
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1 FROM incidents LIMIT 1"))
            db.execute(text("SELECT 1 FROM investigation_runs LIMIT 1"))
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _db_ready(), reason="Postgres + migrations not available")

HEADERS = {"Authorization": "Bearer dev-token"}


@pytest.fixture
def queue():
    q = InMemoryQueue()
    app.dependency_overrides[get_queue] = lambda: q
    yield q
    app.dependency_overrides.clear()


def _payload(fp: str, status="firing"):
    return {
        "alerts": [
            {
                "status": status,
                "labels": {
                    "alertname": "HighErrorRate",
                    "service": "demo-shop",
                    "severity": "high",
                },
                "annotations": {"summary": "5xx above 5%"},
                "startsAt": "2026-12-02T10:00:00Z",
                "fingerprint": fp,
            }
        ]
    }


def _cleanup(fp: str):
    with SessionLocal() as db:
        db.execute(delete(Incident).where(Incident.fingerprint.like(f"am:{fp}:%")))
        db.commit()


def test_webhook_requires_token(queue):
    client = TestClient(app)
    assert client.post("/webhooks/alertmanager", json=_payload("x")).status_code == 401
    bad = {"Authorization": "Bearer wrong"}
    assert client.post("/webhooks/alertmanager", json=_payload("x"), headers=bad).status_code == 401


def test_webhook_creates_one_incident_and_one_message_even_when_repeated(queue):
    client = TestClient(app)
    fp = uuid.uuid4().hex
    try:
        first = client.post("/webhooks/alertmanager", json=_payload(fp), headers=HEADERS)
        second = client.post("/webhooks/alertmanager", json=_payload(fp), headers=HEADERS)
        assert first.json() == {"created": 1, "queued": 1, "resolved": 0}
        assert second.json() == {"created": 0, "queued": 0, "resolved": 0}
        assert queue.depth() == 1

        resolved = client.post(
            "/webhooks/alertmanager", json=_payload(fp, "resolved"), headers=HEADERS
        )
        assert resolved.json()["resolved"] == 1
    finally:
        _cleanup(fp)


def test_queue_failure_returns_503_and_retry_succeeds(queue):
    client = TestClient(app)
    fp = uuid.uuid4().hex
    good_publish = queue.publish

    def broken(_body):
        raise ConnectionError("queue down")

    try:
        queue.publish = broken
        r = client.post("/webhooks/alertmanager", json=_payload(fp), headers=HEADERS)
        assert r.status_code == 503  # Alertmanager will retry
        queue.publish = good_publish
        r = client.post("/webhooks/alertmanager", json=_payload(fp), headers=HEADERS)
        assert r.json()["queued"] == 1 and queue.depth() == 1  # retry enqueues it
    finally:
        _cleanup(fp)


def test_worker_processes_queued_incident_against_real_database(queue):
    client = TestClient(app)
    fp = uuid.uuid4().hex
    result = {
        "category": "error_rate_spike",
        "confidence": 0.7,
        "summary": "[error_rate_spike] test",
        "recommended_action": "restart_workload",
        "approval_status": "pending",
        "citations": ["rb-error-spike#1"],
        "evidence": ["5xx ratio is high"],
        "model": "fake",
        "input_tokens": 0,
        "output_tokens": 0,
    }
    try:
        client.post("/webhooks/alertmanager", json=_payload(fp), headers=HEADERS)
        (msg,) = queue.receive()
        store = SqlStore(engine)
        assert process_message(msg.body, store, lambda *_: result) == "done"
        assert process_message(msg.body, store, lambda *_: result) == "skipped"

        incident_id = msg.body["incident_id"]
        got = client.get(f"/incidents/{incident_id}").json()
        assert got["status"] == "investigated" and got["summary"] == "[error_rate_spike] test"
        runs = client.get(f"/incidents/{incident_id}/investigations").json()
        assert len(runs) == 1
        assert runs[0]["status"] == "succeeded"
        assert runs[0]["citations"] == ["rb-error-spike#1"]
    finally:
        _cleanup(fp)
