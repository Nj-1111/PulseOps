from fastapi import Depends, FastAPI, HTTPException, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .db import get_db
from .models import Incident
from .schemas import IncidentCreate, IncidentOut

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
