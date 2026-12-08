import uuid

import pytest
from fastapi.testclient import TestClient

from app import ratelimit
from app.main import app
from app.ratelimit import SlidingWindowLimiter, client_ip


class Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def test_allows_up_to_the_limit_then_blocks():
    clock = Clock()
    lim = SlidingWindowLimiter(3, 60, clock)
    assert [lim.check("a") for _ in range(3)] == [None, None, None]
    wait = lim.check("a")
    assert wait == pytest.approx(60.0)


def test_window_slides():
    clock = Clock()
    lim = SlidingWindowLimiter(2, 60, clock)
    lim.check("a")
    clock.t += 30
    lim.check("a")
    assert lim.check("a") == pytest.approx(30.0)  # oldest hit expires in 30 s
    clock.t += 31
    assert lim.check("a") is None


def test_keys_are_independent():
    lim = SlidingWindowLimiter(1, 60, Clock())
    assert lim.check("a") is None
    assert lim.check("b") is None
    assert lim.check("a") is not None


def test_zero_disables():
    lim = SlidingWindowLimiter(0, 60, Clock())
    assert all(lim.check("a") is None for _ in range(100))


class FakeRequest:
    def __init__(self, xff=None, host="10.0.0.9"):
        self.headers = {"x-forwarded-for": xff} if xff else {}
        self.client = type("C", (), {"host": host})()


def test_client_ip_uses_tcp_peer_by_default(monkeypatch):
    monkeypatch.setattr(ratelimit.settings, "trusted_proxy_hops", 0)
    assert client_ip(FakeRequest("1.2.3.4")) == "10.0.0.9"


def test_client_ip_trusts_only_the_rightmost_entry_behind_the_alb(monkeypatch):
    monkeypatch.setattr(ratelimit.settings, "trusted_proxy_hops", 1)
    # "6.6.6.6" was forged by the client; the ALB appended the real address last.
    assert client_ip(FakeRequest("6.6.6.6, 203.0.113.7")) == "203.0.113.7"
    assert client_ip(FakeRequest()) == "10.0.0.9"  # header missing: fall back to the peer


def test_approve_is_rate_limited_before_the_token_is_checked(monkeypatch):
    monkeypatch.setattr(ratelimit, "actions_limiter", SlidingWindowLimiter(3, 60, Clock()))
    # the dependency looks the limiter up by module global, so patch the name it uses
    monkeypatch.setattr(ratelimit.settings, "trusted_proxy_hops", 0)
    client = TestClient(app)
    path = f"/actions/{uuid.uuid4()}/approve"
    body = {"operator": "x"}
    codes = [client.post(path, json=body, headers={"X-Operator-Token": "wrong"}).status_code
             for _ in range(5)]
    assert codes == [401, 401, 401, 429, 429]
    r = client.post(path, json=body, headers={"X-Operator-Token": "wrong"})
    assert r.status_code == 429 and int(r.headers["Retry-After"]) >= 1
