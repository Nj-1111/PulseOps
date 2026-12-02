import uuid

from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from pulseops_shared.queueing import Queue

from .alerts import parse_alertmanager
from .db import get_db
from .deps import get_queue, require_webhook_token
from .models import Incident, InvestigationRun
from .schemas import AlertmanagerWebhook, IncidentCreate, IncidentOut, InvestigationOut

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
