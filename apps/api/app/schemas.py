import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class IncidentCreate(BaseModel):
    fingerprint: str = Field(min_length=1, max_length=128)
    service_name: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=1, max_length=300)
    severity: Literal["low", "medium", "high", "critical"] = "medium"


class IncidentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    fingerprint: str
    service_name: str
    title: str
    severity: str
    status: str
    summary: str | None = None
    created_at: datetime


class InvestigationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    incident_id: uuid.UUID
    status: str
    category: str | None = None
    confidence: float | None = None
    summary: str | None = None
    recommended_action: str | None = None
    approval_status: str | None = None
    citations: list | None = None
    evidence: list | None = None
    model: str | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    error: str | None = None
    started_at: datetime
    finished_at: datetime | None = None


class AlertmanagerWebhook(BaseModel):
    """Only the part of the Alertmanager payload we use; extra fields are ignored."""

    alerts: list[dict[str, Any]] = Field(default_factory=list, max_length=100)


class ActionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    incident_id: uuid.UUID
    run_id: uuid.UUID
    action: str
    status: str
    created_at: datetime
    expires_at: datetime
    decided_by: str | None = None
    decided_at: datetime | None = None
    decision_note: str | None = None
    executed_at: datetime | None = None
    finished_at: datetime | None = None
    result: str | None = None


class Decision(BaseModel):
    operator: str = Field(min_length=1, max_length=100)
    note: str | None = Field(default=None, max_length=500)


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    incident_id: uuid.UUID
    action_id: uuid.UUID | None = None
    actor: str
    event: str
    detail: dict | None = None
    created_at: datetime
