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
    def propose_action(self, incident_id: str, run_id: str, action: str) -> str: ...
    def claim_action(self, action_id: str) -> dict | None: ...
    def finish_action(self, action_id: str, status: str, result: str) -> None: ...


class SqlStore:
    def __init__(self, engine: Engine, approval_ttl_minutes: int = 30):
        self._engine = engine
        self._approval_ttl_minutes = approval_ttl_minutes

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

    def propose_action(self, incident_id: str, run_id: str, action: str) -> str:
        """Record the AI's proposal as 'pending_approval'. Older open proposals are superseded."""
        action_id = str(uuid.uuid4())
        with self._engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE remediation_actions SET status = 'superseded' "
                    "WHERE incident_id = CAST(:iid AS uuid) AND status = 'pending_approval'"
                ),
                {"iid": incident_id},
            )
            conn.execute(
                text(
                    "INSERT INTO remediation_actions "
                    "(id, incident_id, run_id, action, status, created_at, expires_at) "
                    "VALUES (CAST(:id AS uuid), CAST(:iid AS uuid), CAST(:rid AS uuid), :action, "
                    "'pending_approval', now(), now() + (:ttl * interval '1 minute'))"
                ),
                {
                    "id": action_id,
                    "iid": incident_id,
                    "rid": run_id,
                    "action": action,
                    "ttl": self._approval_ttl_minutes,
                },
            )
            self._audit(conn, incident_id, action_id, "worker", "proposed", {"action": action})
        return action_id

    def claim_action(self, action_id: str) -> dict | None:
        """approved -> executing, atomically. Returns None if it is not (or no longer) approved.

        This is what makes a duplicate queue message harmless: only the first one wins the claim.
        """
        with self._engine.begin() as conn:
            row = conn.execute(
                text(
                    "UPDATE remediation_actions a SET status = 'executing', executed_at = now() "
                    "FROM incidents i "
                    "WHERE a.id = CAST(:id AS uuid) AND a.status = 'approved' "
                    "AND i.id = a.incident_id "
                    "RETURNING a.id, a.incident_id, a.action, i.service_name"
                ),
                {"id": action_id},
            ).first()
            if row is None:
                return None
            claimed = {
                "id": str(row.id),
                "incident_id": str(row.incident_id),
                "action": row.action,
                "service_name": row.service_name,
            }
            self._audit(conn, claimed["incident_id"], action_id, "worker", "executing", None)
        return claimed

    def finish_action(self, action_id: str, status: str, result: str) -> None:
        with self._engine.begin() as conn:
            row = conn.execute(
                text(
                    "UPDATE remediation_actions SET status = :status, result = :result, "
                    "finished_at = now() WHERE id = CAST(:id AS uuid) AND status = 'executing' "
                    "RETURNING incident_id"
                ),
                {"id": action_id, "status": status, "result": result},
            ).first()
            if row is not None:
                self._audit(
                    conn, str(row.incident_id), action_id, "worker", status, {"result": result}
                )

    @staticmethod
    def _audit(conn, incident_id: str, action_id: str, actor: str, event: str, detail) -> None:
        conn.execute(
            text(
                "INSERT INTO audit_events "
                "(id, incident_id, action_id, actor, event, detail, created_at) "
                "VALUES (CAST(:id AS uuid), CAST(:iid AS uuid), CAST(:aid AS uuid), :actor, "
                ":event, CAST(:detail AS jsonb), now())"
            ),
            {
                "id": str(uuid.uuid4()),
                "iid": incident_id,
                "aid": action_id,
                "actor": actor,
                "event": event,
                "detail": None if detail is None else json.dumps(detail),
            },
        )


class InMemoryStore:
    def __init__(self, incidents: dict[str, dict] | None = None):
        self.incidents = incidents or {}
        self.runs: dict[str, dict] = {}
        self.actions: dict[str, dict] = {}
        self.audit: list[tuple[str, str]] = []  # (action_id, event)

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

    def propose_action(self, incident_id: str, run_id: str, action: str) -> str:
        for a in self.actions.values():
            if a["incident_id"] == incident_id and a["status"] == "pending_approval":
                a["status"] = "superseded"
        action_id = uuid.uuid4().hex
        self.actions[action_id] = {
            "incident_id": incident_id,
            "run_id": run_id,
            "action": action,
            "status": "pending_approval",
        }
        self.audit.append((action_id, "proposed"))
        return action_id

    def claim_action(self, action_id: str) -> dict | None:
        a = self.actions.get(action_id)
        if a is None or a["status"] != "approved":
            return None
        a["status"] = "executing"
        self.audit.append((action_id, "executing"))
        inc = self.incidents[a["incident_id"]]
        return {
            "id": action_id,
            "incident_id": a["incident_id"],
            "action": a["action"],
            "service_name": inc["service_name"],
        }

    def finish_action(self, action_id: str, status: str, result: str) -> None:
        a = self.actions[action_id]
        if a["status"] == "executing":
            a.update(status=status, result=result)
            self.audit.append((action_id, status))
