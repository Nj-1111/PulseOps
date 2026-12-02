"""Demo 'shop' service: the monitored system. Has switchable fault injection."""

import asyncio
import os
import random
import time
from collections import deque
from datetime import UTC, datetime

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from pydantic import BaseModel, Field

app = FastAPI(title="demo-shop")

REQS = Counter("http_requests_total", "Total HTTP requests", ["method", "path", "status"])
LAT = Histogram(
    "http_request_duration_seconds",
    "Request latency in seconds",
    ["method", "path"],
    buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)


class Faults(BaseModel):
    error_rate: float = Field(0.0, ge=0, le=1)
    latency_ms: int = Field(0, ge=0, le=10000)


faults = Faults(
    error_rate=float(os.getenv("ERROR_RATE", "0")),
    latency_ms=int(os.getenv("LATENCY_MS", "0")),
)
ORDERS: list[dict] = []
LOGS: deque[dict] = deque(maxlen=500)  # in-memory stand-in for Loki until Phase 8


def log(level: str, message: str) -> None:
    LOGS.append({"ts": datetime.now(UTC).isoformat(), "level": level, "message": message})


@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        response = JSONResponse({"detail": "internal error"}, status_code=500)
    # Only fixed paths are used as labels on purpose: IDs in labels explode cardinality.
    if request.url.path != "/metrics":
        elapsed = time.perf_counter() - start
        REQS.labels(request.method, request.url.path, str(response.status_code)).inc()
        LAT.labels(request.method, request.url.path).observe(elapsed)
        if response.status_code >= 500:
            log("ERROR", f"{request.method} {request.url.path} -> {response.status_code}")
        elif elapsed > 1.0:
            log("WARN", f"{request.method} {request.url.path} slow response {elapsed:.1f}s")
    return response


async def apply_faults() -> None:
    if faults.latency_ms:
        await asyncio.sleep(faults.latency_ms / 1000)
    if random.random() < faults.error_rate:
        raise HTTPException(status_code=500, detail="injected fault")


@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/health/ready")
def ready():
    return {"status": "ready"}


@app.get("/orders")
async def list_orders():
    await apply_faults()
    return ORDERS[-50:]


@app.post("/orders", status_code=201)
async def create_order(item: dict):
    await apply_faults()
    order = {"id": len(ORDERS) + 1, "item": item.get("item", "unknown")}
    ORDERS.append(order)
    return order


@app.get("/admin/faults")
def get_faults():
    return faults


@app.post("/admin/faults")
def set_faults(new: Faults):
    faults.error_rate = new.error_rate
    faults.latency_ms = new.latency_ms
    return faults


@app.get("/admin/logs")
def get_logs(limit: int = 100):
    return list(LOGS)[-max(1, min(limit, 500)) :]


@app.get("/metrics")
def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
