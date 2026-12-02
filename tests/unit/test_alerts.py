from app.alerts import parse_alertmanager


def _alert(**over):
    base = {
        "status": "firing",
        "labels": {"alertname": "HighErrorRate", "service": "demo-shop", "severity": "high"},
        "annotations": {"summary": "5xx above 5%"},
        "startsAt": "2026-12-02T10:00:00Z",
        "fingerprint": "abc123",
    }
    base.update(over)
    return base


def test_parses_firing_alert():
    (ev,) = parse_alertmanager({"alerts": [_alert()]})
    assert ev.status == "firing"
    assert ev.service_name == "demo-shop"
    assert ev.severity == "high"
    assert ev.title == "5xx above 5%"
    assert ev.fingerprint == "am:abc123:2026-12-02T10:00:00Z"


def test_same_alert_same_key_but_new_episode_new_key():
    a = parse_alertmanager({"alerts": [_alert()]})[0]
    b = parse_alertmanager({"alerts": [_alert()]})[0]
    c = parse_alertmanager({"alerts": [_alert(startsAt="2026-12-02T11:00:00Z")]})[0]
    assert a.fingerprint == b.fingerprint
    assert a.fingerprint != c.fingerprint


def test_resolved_status_and_severity_mapping():
    labels = {"alertname": "X", "service": "demo-shop", "severity": "warning"}
    (ev,) = parse_alertmanager({"alerts": [_alert(status="resolved", labels=labels)]})
    assert ev.status == "resolved"
    assert ev.severity == "medium"


def test_hostile_service_label_becomes_unknown():
    labels = {"alertname": "X", "service": 'x"} or vector(1) #', "severity": "high"}
    (ev,) = parse_alertmanager({"alerts": [_alert(labels=labels)]})
    assert ev.service_name == "unknown"


def test_missing_fields_do_not_crash():
    (ev,) = parse_alertmanager({"alerts": [{}]})
    assert ev.title == "Alert" and ev.service_name == "unknown" and ev.severity == "medium"
    assert parse_alertmanager({}) == []


def test_key_is_capped_at_128_chars():
    (ev,) = parse_alertmanager({"alerts": [_alert(fingerprint="f" * 500)]})
    assert len(ev.fingerprint) == 128
