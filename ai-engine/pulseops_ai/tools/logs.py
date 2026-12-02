"""Read-only log sources. Loki is the real backend; the demo service's log buffer is a stand-in."""

import re
import time
from collections import Counter

import httpx

_SERVICE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def compress_lines(lines: list[str], max_out: int = 15) -> list[str]:
    """Collapse repeated lines ('... (x13)') so the prompt stays small."""
    counts = Counter(lines)
    ordered = [line for line, _ in counts.most_common(max_out)]
    return [f"{line} (x{counts[line]})" if counts[line] > 1 else line for line in ordered]


class DemoLogSource:
    """Reads the demo service's /admin/logs ring buffer."""

    def __init__(self, url: str = "http://localhost:8001/admin/logs", timeout: float = 5.0):
        self._url = url
        self._timeout = timeout

    def fetch(self, service: str) -> list[str]:
        resp = httpx.get(self._url, params={"limit": 200}, timeout=self._timeout)
        resp.raise_for_status()
        return compress_lines([f"{e['level']} {e['message']}" for e in resp.json()])


class LokiClient:
    def __init__(
        self,
        base_url: str = "http://localhost:3100",
        timeout: float = 10.0,
        transport: httpx.BaseTransport | None = None,
    ):
        self._http = httpx.Client(
            base_url=base_url.rstrip("/"), timeout=timeout, transport=transport
        )

    def fetch(self, service: str, minutes: int = 10, limit: int = 200) -> list[str]:
        if not _SERVICE_RE.match(service):
            raise ValueError(f"invalid service name: {service!r}")
        minutes = max(1, min(minutes, 60))  # hard cap on the time window
        now_ns = time.time_ns()
        resp = self._http.get(
            "/loki/api/v1/query_range",
            params={
                "query": f'{{service="{service}"}} |~ "(?i)error|warn|exception"',
                "start": now_ns - minutes * 60 * 1_000_000_000,
                "end": now_ns,
                "limit": min(limit, 500),
            },
        )
        resp.raise_for_status()
        lines = [v[1] for stream in resp.json()["data"]["result"] for v in stream["values"]]
        return compress_lines(lines)
