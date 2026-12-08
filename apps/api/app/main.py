import uuid
from datetime import UTC, datetime

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from pulseops_shared.queueing import Queue

from .alerts import parse_alertmanager
from .db import get_db
from .deps import get_queue, require_operator_token, require_webhook_token
from .models import AuditEvent, Incident, InvestigationRun, RemediationAction
from .ratelimit import limit_actions
from .schemas import (
    ActionOut,
    AlertmanagerWebhook,
    AuditOut,
    Decision,
    IncidentCreate,
    IncidentOut,
    InvestigationOut,
)

app = FastAPI(title="PulseOps API")

# Local development only: allow the Next.js dev server to call the API from the browser.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health/live")
def live():
    return {"status": "ok"}


@app.get("/health/ready")
def ready(db: Session = Depends(get_db)):
    try:
        db.execute(text("SELECT 1"))
    except Exception:
        raise HTTPException(status_code=503, detail="database unavailable") from None
    return {"status": "ready"}


def _by_fingerprint(db: Session, fingerprint: str):
    return db.scalar(select(Incident).where(Incident.fingerprint == fingerprint))


@app.post("/incidents", response_model=IncidentOut, status_code=201)
def create_incident(payload: IncidentCreate, response: Response, db: Session = Depends(get_db)):
    # Idempotency: the same fingerprint never creates a second incident.
    existing = _by_fingerprint(db, payload.fingerprint)
    if existing:
        response.status_code = 200
        return existing
    incident = Incident(**payload.model_dump())
    db.add(incident)
    try:
        db.commit()
    except IntegrityError:  # two requests raced; the unique index caught it
        db.rollback()
        response.status_code = 200
        return _by_fingerprint(db, payload.fingerprint)
    return incident


@app.get("/incidents", response_model=list[IncidentOut])
def list_incidents(db: Session = Depends(get_db)):
    return db.scalars(select(Incident).order_by(Incident.created_at.desc()).limit(100)).all()


@app.get("/incidents/{incident_id}", response_model=IncidentOut)
def get_incident(incident_id: uuid.UUID, db: Session = Depends(get_db)):
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="incident not found")
    return incident


@app.get("/incidents/{incident_id}/investigations", response_model=list[InvestigationOut])
def list_investigations(incident_id: uuid.UUID, db: Session = Depends(get_db)):
    stmt = (
        select(InvestigationRun)
        .where(InvestigationRun.incident_id == incident_id)
        .order_by(InvestigationRun.started_at.desc())
    )
    return db.scalars(stmt).all()


# ---------------------------------------------------------------------------------------------
# Remediation: the AI proposes, a human decides, only then does the worker execute.
# ---------------------------------------------------------------------------------------------


@app.get("/incidents/{incident_id}/actions", response_model=list[ActionOut])
def list_actions(incident_id: uuid.UUID, db: Session = Depends(get_db)):
    stmt = (
        select(RemediationAction)
        .where(RemediationAction.incident_id == incident_id)
        .order_by(RemediationAction.created_at.desc())
    )
    return db.scalars(stmt).all()


@app.get("/incidents/{incident_id}/audit", response_model=list[AuditOut])
def list_audit(incident_id: uuid.UUID, db: Session = Depends(get_db)):
    stmt = (
        select(AuditEvent)
        .where(AuditEvent.incident_id == incident_id)
        .order_by(AuditEvent.created_at.asc())
    )
    return db.scalars(stmt).all()


def _audit(db: Session, action: RemediationAction, actor: str, event: str, detail=None) -> None:
    db.add(
        AuditEvent(
            incident_id=action.incident_id,
            action_id=action.id,
            actor=actor,
            event=event,
            detail=detail,
        )
    )


def _decidable_action(db: Session, action_id: uuid.UUID) -> RemediationAction:
    """Load an action and refuse (409) anything that is no longer a live proposal."""
    action = db.get(RemediationAction, action_id)
    if action is None:
        raise HTTPException(status_code=404, detail="action not found")
    if action.status != "pending_approval":
        raise HTTPException(status_code=409, detail=f"action is already {action.status}")
    if action.expires_at <= datetime.now(UTC):
        action.status = "expired"
        _audit(db, action, "system", "expired")
        db.commit()
        raise HTTPException(status_code=409, detail="proposal expired; investigate again")
    incident = db.get(Incident, action.incident_id)
    if incident is not None and incident.status == "resolved":
        raise HTTPException(status_code=409, detail="incident is already resolved")
    return action


def _transition(
    db: Session, action: RemediationAction, new_status: str, decision: Decision
) -> None:
    """pending_approval -> new_status as ONE atomic UPDATE.

    Two operators clicking at the same moment: only one UPDATE matches the WHERE clause, the
    other sees rowcount 0 and gets a 409. This is what makes "approve twice" safe.
    """
    result = db.execute(
        update(RemediationAction)
        .where(RemediationAction.id == action.id, RemediationAction.status == "pending_approval")
        .values(
            status=new_status,
            decided_by=decision.operator,
            decided_at=datetime.now(UTC),
            decision_note=decision.note,
        )
    )
    if result.rowcount == 0:
        db.rollback()
        raise HTTPException(status_code=409, detail="action was decided by someone else")
    _audit(db, action, decision.operator, new_status, {"note": decision.note})
    db.commit()


@app.post(
    "/actions/{action_id}/approve",
    response_model=ActionOut,
    dependencies=[Depends(limit_actions), Depends(require_operator_token)],
)
def approve_action(
    action_id: uuid.UUID,
    decision: Decision,
    db: Session = Depends(get_db),
    queue: Queue = Depends(get_queue),
):
    action = _decidable_action(db, action_id)
    _transition(db, action, "approved", decision)
    try:
        queue.publish({"type": "action.approved", "action_id": str(action.id)})
    except Exception:
        # Not queued = not going to run. Put it back so the operator can try again.
        db.execute(
            update(RemediationAction)
            .where(RemediationAction.id == action.id, RemediationAction.status == "approved")
            .values(status="pending_approval", decided_by=None, decided_at=None)
        )
        _audit(db, action, "system", "approval_not_queued")
        db.commit()
        raise HTTPException(status_code=503, detail="queue unavailable") from None
    db.refresh(action)
    return action


@app.post(
    "/actions/{action_id}/reject",
    response_model=ActionOut,
    dependencies=[Depends(limit_actions), Depends(require_operator_token)],
)
def reject_action(action_id: uuid.UUID, decision: Decision, db: Session = Depends(get_db)):
    action = _decidable_action(db, action_id)
    _transition(db, action, "rejected", decision)
    db.refresh(action)
    return action


def _enqueue(db: Session, queue: Queue, incident: Incident, force: bool = False) -> None:
    """Mark queued BEFORE publishing so the worker can never be overtaken by our status write.

    If publishing fails we roll the status back to 'open' and raise 503, so Alertmanager's retry
    (or the next call) enqueues it again.
    """
    incident.status = "queued"
    db.commit()
    try:
        queue.publish({"type": "incident.created", "incident_id": str(incident.id), "force": force})
    except Exception:
        incident.status = "open"
        db.commit()
        raise HTTPException(status_code=503, detail="queue unavailable") from None


@app.post("/incidents/{incident_id}/investigate", status_code=202)
def reinvestigate(
    incident_id: uuid.UUID, db: Session = Depends(get_db), queue: Queue = Depends(get_queue)
):
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="incident not found")
    _enqueue(db, queue, incident, force=True)
    return {"status": "queued"}


@app.post("/webhooks/alertmanager", dependencies=[Depends(require_webhook_token)])
def alertmanager_webhook(
    payload: AlertmanagerWebhook,
    db: Session = Depends(get_db),
    queue: Queue = Depends(get_queue),
):
    created = queued = resolved = 0
    for event in parse_alertmanager(payload.model_dump()):
        incident = _by_fingerprint(db, event.fingerprint)

        if event.status == "resolved":
            if incident and incident.status != "resolved":
                incident.status = "resolved"
                db.commit()
                resolved += 1
            continue

        if incident is None:
            incident = Incident(
                fingerprint=event.fingerprint,
                service_name=event.service_name,
                title=event.title,
                severity=event.severity,
            )
            db.add(incident)
            try:
                db.commit()
                created += 1
            except IntegrityError:  # concurrent delivery of the same alert
                db.rollback()
                incident = _by_fingerprint(db, event.fingerprint)

        if incident is not None and incident.status == "open":
            _enqueue(db, queue, incident)
            queued += 1

    return {"created": created, "queued": queued, "resolved": resolved}
