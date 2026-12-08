"""A small in-process rate limiter: the second layer behind the AWS WAF.

Why have it when WAF already rate-limits?
  * WAF counts per IP over 5 minutes and reacts with a delay; this one answers at once (per minute).
  * It also protects the API when it is reached WITHOUT the WAF (port-forward, in-cluster callers).
Limits: state lives in this process (one API pod = one counter). With several API replicas each pod
would count separately; a shared store such as Redis would be the next step.
"""

import math
import threading
import time
from collections import defaultdict, deque
from collections.abc import Callable

from fastapi import HTTPException, Request

from .config import settings


class SlidingWindowLimiter:
    """Allows `limit` hits per `window_s` seconds for each key. limit <= 0 means disabled."""

    def __init__(
        self, limit: int, window_s: float = 60.0, clock: Callable[[], float] = time.monotonic
    ):
        self.limit = limit
        self.window_s = window_s
        self._clock = clock
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def check(self, key: str) -> float | None:
        """None = allowed (and counted). Otherwise the number of seconds until a hit is allowed."""
        if self.limit <= 0:
            return None
        now = self._clock()
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - self.window_s:
                hits.popleft()
            if len(hits) >= self.limit:
                return max(hits[0] + self.window_s - now, 0.0)
            hits.append(now)
            if len(self._hits) > 10_000:  # keep memory bounded: forget keys with no recent hits
                for k in [k for k, v in self._hits.items() if not v]:
                    del self._hits[k]
            return None

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


def client_ip(request: Request) -> str:
    """The caller's IP.

    Behind the ALB the TCP peer is the load balancer, so the real client is in X-Forwarded-For.
    The ALB APPENDS the address it saw, so only the right-most entry can be trusted; entries to its
    left were supplied by the client and can be forged. TRUSTED_PROXY_HOPS=1 means "one proxy (the
    ALB) is in front of me"; 0 means "none, use the TCP peer".
    """
    hops = settings.trusted_proxy_hops
    if hops > 0:
        header = request.headers.get("x-forwarded-for", "")
        parts = [p.strip() for p in header.split(",") if p.strip()]
        if len(parts) >= hops:
            return parts[-hops]
    return request.client.host if request.client else "unknown"


actions_limiter = SlidingWindowLimiter(settings.actions_rate_limit_per_minute, 60.0)


def limit_actions(request: Request) -> None:
    """FastAPI dependency for approve/reject. Runs BEFORE the token check, so guessing the
    operator token is throttled too."""
    wait = actions_limiter.check(client_ip(request))
    if wait is not None:
        raise HTTPException(
            status_code=429,
            detail="too many requests",
            headers={"Retry-After": str(max(1, math.ceil(wait)))},
        )
