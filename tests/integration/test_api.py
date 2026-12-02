"""Integration tests: need `make up` and `make migrate` first. Skipped if the DB is down."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, text

from app.db import SessionLocal
from app.main import app
from app.models import Incident


def _db_available() -> bool:
    try:
        with SessionLocal() as db:
            db.execute(text("SELECT 1 FROM incidents LIMIT 1"))
        return True
    except Exception:
        return False


pytestmark = pytest.mark.skipif(not _db_available(), reason="Postgres/migrations not available")

client = TestClient(app)


def test_ready():
    assert client.get("/health/ready").status_code == 200


def test_create_incident_is_idempotent():
    fingerprint = f"test-{uuid.uuid4()}"
    payload = {
        "fingerprint": fingerprint,
        "service_name": "demo-shop",
        "title": "High 5xx rate",
        "severity": "high",
    }
    try:
        first = client.post("/incidents", json=payload)
        second = client.post("/incidents", json=payload)
        assert first.status_code == 201
        assert second.status_code == 200
        assert first.json()["id"] == second.json()["id"]
    finally:
        with SessionLocal() as db:
            db.execute(delete(Incident).where(Incident.fingerprint == fingerprint))
            db.commit()


def test_invalid_severity_rejected():
    r = client.post(
        "/incidents",
        json={"fingerprint": "x", "service_name": "s", "title": "t", "severity": "bogus"},
    )
    assert r.status_code == 422
