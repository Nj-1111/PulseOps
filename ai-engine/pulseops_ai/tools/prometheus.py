"""Read-only Prometheus client with fixed, vetted queries (the model never writes PromQL)."""

import math
import re

import httpx

_SERVICE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")

QUERIES = {
    "request_rate": 'sum(rate(http_requests_total{{service="{s}"}}[2m]))',
    "error_ratio": (
        'sum(rate(http_requests_total{{service="{s}",status=~"5.."}}[2m]))'
        ' / sum(rate(http_requests_total{{service="{s}"}}[2m]))'
    ),
    "p95_latency_s": (
        "histogram_quantile(0.95, sum by (le) "
        '(rate(http_request_duration_seconds_bucket{{service="{s}"}}[2m])))'
    ),
}


class PrometheusClient:
    def __init__(
        self,
        base_url: str = "http://localhost:9090",
        timeout: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ):
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"), timeout=timeout, transport=transport
        )

    def _scalar(self, query: str) -> float | None:
        resp = self._http.get("/api/v1/query", params={"query": query})
        resp.raise_for_status()
        result = resp.json()["data"]["result"]
        if not result:
            return None
        value = float(result[0]["value"][1])
        return None if math.isnan(value) else value

    def service_metrics(self, service: str) -> dict:
        if not _SERVICE_RE.match(service):  # prevents PromQL injection through the name
            raise ValueError(f"invalid service name: {service!r}")
        out = {name: self._scalar(q.format(s=service)) for name, q in QUERIES.items()}
        if out["error_ratio"] is None and (out["request_rate"] or 0) > 0:
            out["error_ratio"] = 0.0  # traffic exists but no 5xx series
        return out
