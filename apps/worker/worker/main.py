"""Worker entry point: python -m worker.main  (see `make worker`)."""

import logging
import os
import signal
import threading
from pathlib import Path

from sqlalchemy import create_engine

from pulseops_shared.env import load_env_file
from pulseops_shared.queueing import build_queue_from_env

from .handler import poll_once
from .investigator import make_investigator
from .store import SqlStore

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DB = "postgresql+psycopg://pulseops:pulseops@localhost:5432/pulseops"


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    log = logging.getLogger("worker")
    load_env_file(REPO_ROOT / ".env")

    engine = create_engine(os.getenv("DATABASE_URL", DEFAULT_DB), pool_pre_ping=True)
    store = SqlStore(engine)
    investigate = make_investigator(engine)

    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):  # finish the current message, then exit
        signal.signal(sig, lambda *_: stop.set())

    queue = None
    log.info("worker started (provider=%s)", os.getenv("LLM_PROVIDER", "fake"))
    while not stop.is_set():
        try:
            if queue is None:
                queue = build_queue_from_env()
                log.info("connected to queue")
            poll_once(queue, store, investigate, wait_s=10)
        except Exception:
            log.exception("poll failed; retrying in 5s")
            queue = None
            stop.wait(5)
    log.info("worker stopped")


if __name__ == "__main__":
    main()
