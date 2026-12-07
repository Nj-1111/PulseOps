import secrets

from fastapi import Header, HTTPException

from pulseops_shared.queueing import Queue, build_queue_from_env

from .config import settings

_queue: Queue | None = None


def get_queue() -> Queue:
    """Lazy singleton so the API still starts when the queue is down; requests get a 503."""
    global _queue
    if _queue is None:
        try:
            _queue = build_queue_from_env()
        except Exception:
            raise HTTPException(status_code=503, detail="queue unavailable") from None
    return _queue


def require_webhook_token(authorization: str = Header(default="")) -> None:
    expected = f"Bearer {settings.webhook_token}"
    if not secrets.compare_digest(authorization.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="invalid webhook token")


def require_operator_token(x_operator_token: str = Header(default="")) -> None:
    if not secrets.compare_digest(x_operator_token.encode(), settings.operator_token.encode()):
        raise HTTPException(status_code=401, detail="invalid operator token")
