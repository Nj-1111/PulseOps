"""Turn an Alertmanager webhook payload into incident events (pure functions, easy to test)."""

import re
from dataclasses import dataclass
from typing import Any

SERVICE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

SEVERITY_MAP = {
    "low": "low",
    "info": "low",
    "medium": "medium",
    "warning": "medium",
    "high": "high",
    "error": "high",
    "critical": "critical",
    "page": "critical",
}


@dataclass(frozen=True)
class AlertEvent:
    fingerprint: str  # idempotency key: same alert episode -> same key
    status: str  # "firing" | "resolved"
    service_name: str
    title: str
    severity: str


def parse_alertmanager(payload: dict[str, Any]) -> list[AlertEvent]:
    events: list[AlertEvent] = []
    for alert in payload.get("alerts", []):
        labels = alert.get("labels") or {}
        annotations = alert.get("annotations") or {}
        # fingerprint identifies the alert; startsAt separates one firing episode from the next
        base = alert.get("fingerprint") or labels.get("alertname") or "alert"
        key = f"am:{base}:{alert.get('startsAt', '')}"[:128]

        service = str(labels.get("service") or labels.get("job") or "unknown")
        if not SERVICE_RE.match(service):  # this value later reaches PromQL, so keep it strict
            service = "unknown"

        severity = SEVERITY_MAP.get(str(labels.get("severity", "")).lower(), "medium")
        title = str(annotations.get("summary") or labels.get("alertname") or "Alert")[:300]
        status = "resolved" if alert.get("status") == "resolved" else "firing"
        events.append(AlertEvent(key, status, service, title, severity))
    return events
