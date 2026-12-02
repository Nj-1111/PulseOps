"""Persistence for the worker. SqlStore is real; InMemoryStore is for tests.

Plain SQL on purpose: the database schema is the contract between the API and the worker,
so the worker does not import the API's code.
"""

import json
import uuid
from typing import Protocol

from sqlalchemy import Engine, text


class Store(Protocol):
    def get_incident(self, incident_id: str) -> dict | None: ...
    def has_successful_run(self, incident_id: str) -> bool: ...
    def mark_investigating(self, incident_id: str) -> None: ...
    def start_run(self, incident_id: str) -> str: ...
    def finish_run(self, run_id: str, result: dict) -> None: ...
    def fail_run(self, run_id: str, error: str) -> None: ...
    def complete_incident(self, incident_id: str, summary: str) -> None: ...


class SqlStore:
    def __init__(self, engine: Engine):
        self._engine = engine

    def get_incident(self, incident_id: str) -> dict | None:
        with self._engine.connect() as conn:
            row = conn.execute(
                text(
                    "SELECT id, service_name, severity, status FROM incidents "
                    "WHERE id = CAST(:id AS uuid)"
                ),
                {"id": incident_id},
            ).first()
        return None if row is None else {**row._mapping, "id": str(row.id)}

    def has_successful_run(self, incident_id: str) -> bool:
        with self._engine.connect() as conn:
            return (
                conn.execute(
                    text(
                        "SELECT 1 FROM investigation_runs "
                        "WHERE incident_id = CAST(:id AS uuid) AND status = 'succeeded' LIMIT 1"
                    ),
                    {"id": incident_id},
                ).first()
                is not None
            )

    def mark_investigating(self, incident_id: str) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE incidents SET status = 'investigating' "
                    "WHERE id = CAST(:id AS uuid) AND status IN ('open', 'queued', 'investigating')"
                ),
                {"id": incident_id},
            )

    def start_run(self, incident_id: str) -> str:
        run_id = str(uuid.uuid4())
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO investigation_runs (id, incident_id, status, started_at) "
                    "VALUES (CAST(:id AS uuid), CAST(:iid AS uuid), 'running', now())"
                ),
                {"id": run_id, "iid": incident_id},
            )
        return run_id

    def finish_run(self, run_id: str, result: dict) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    """
                    UPDATE investigation_runs SET
                        status = 'succeeded', category = :category, confidence = :confidence,
                        summary = :summary, recommended_action = :action,
                        approval_status = :approval,
                        citations = CAST(:citations AS jsonb), evidence = CAST(:evidence AS jsonb),
                        model = :model, input_tokens = :it, output_tokens = :ot,
                        finished_at = now()
                    WHERE id = CAST(:id AS uuid)
                    """
                ),
                {
                    "id": run_id,
                    "category": result["category"],
                    "confidence": result["confidence"],
                    "summary": result["summary"],
                    "action": result["recommended_action"],
                    "approval": result["approval_status"],
                    "citations": json.dumps(result["citations"]),
                    "evidence": json.dumps(result["evidence"]),
                    "model": result["model"],
                    "it": result["input_tokens"],
                    "ot": result["output_tokens"],
                },
            )

    def fail_run(self, run_id: str, error: str) -> None:
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE investigation_runs SET status = 'failed', error = :e, "
                    "finished_at = now() WHERE id = CAST(:id AS uuid)"
                ),
                {"id": run_id, "e": error},
            )

    def complete_incident(self, incident_id: str, summary: str) -> None:
        # Never overwrite 'resolved': an operator or Alertmanager may have closed it meanwhile.
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE incidents SET status = 'investigated', summary = :s "
                    "WHERE id = CAST(:id AS uuid) AND status IN ('queued', 'investigating')"
                ),
                {"id": incident_id, "s": summary},
            )


class InMemoryStore:
    def __init__(self, incidents: dict[str, dict] | None = None):
        self.incidents = incidents or {}
        self.runs: dict[str, dict] = {}

    def get_incident(self, incident_id: str) -> dict | None:
        return self.incidents.get(incident_id)

    def has_successful_run(self, incident_id: str) -> bool:
        return any(
            r["incident_id"] == incident_id and r["status"] == "succeeded"
            for r in self.runs.values()
        )

    def mark_investigating(self, incident_id: str) -> None:
        inc = self.incidents[incident_id]
        if inc["status"] in ("open", "queued", "investigating"):
            inc["status"] = "investigating"

    def start_run(self, incident_id: str) -> str:
        run_id = uuid.uuid4().hex
        self.runs[run_id] = {"incident_id": incident_id, "status": "running"}
        return run_id

    def finish_run(self, run_id: str, result: dict) -> None:
        self.runs[run_id].update(result, status="succeeded")

    def fail_run(self, run_id: str, error: str) -> None:
        self.runs[run_id].update(status="failed", error=error)

    def complete_incident(self, incident_id: str, summary: str) -> None:
        inc = self.incidents[incident_id]
        if inc["status"] in ("queued", "investigating"):
            inc.update(status="investigated", summary=summary)
