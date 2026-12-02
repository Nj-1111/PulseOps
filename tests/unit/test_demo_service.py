import pytest
from fastapi.testclient import TestClient

from shop.main import app, faults

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset_faults():
    faults.error_rate = 0.0
    faults.latency_ms = 0
    yield
    faults.error_rate = 0.0
    faults.latency_ms = 0


def test_health():
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 200


def test_orders_ok_without_faults():
    assert client.get("/orders").status_code == 200


def test_error_injection_returns_500():
    r = client.post("/admin/faults", json={"error_rate": 1.0, "latency_ms": 0})
    assert r.status_code == 200
    assert client.get("/orders").status_code == 500


def test_invalid_fault_values_rejected():
    r = client.post("/admin/faults", json={"error_rate": 5, "latency_ms": 0})
    assert r.status_code == 422


def test_errors_are_logged():
    client.post("/admin/faults", json={"error_rate": 1.0, "latency_ms": 0})
    client.get("/orders")
    logs = client.get("/admin/logs?limit=10").json()
    assert any(e["level"] == "ERROR" and "/orders" in e["message"] for e in logs)


def test_metrics_record_requests():
    client.get("/orders")
    body = client.get("/metrics").text
    assert "http_requests_total" in body
    assert "http_request_duration_seconds" in body
