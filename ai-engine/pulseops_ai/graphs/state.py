from typing import TypedDict


class IncidentState(TypedDict, total=False):
    incident_id: str
    service_name: str
    severity: str
    alerts: list
    plan: list[str]
    metrics_evidence: dict
    log_evidence: list
    trace_evidence: list
    deployment_history: list
    metrics_error: str
    logs_error: str
    deployments_error: str
    evidence_text: str
    retrieved_chunks: list[dict]
    rca_result: dict
    category: str
    probable_root_cause: str | None
    confidence_score: float
    evidence_points: list[str]
    runbook_citations: list[str]
    recommended_action: str | None
    approval_status: str
    remediation_result: str | None
    investigation_summary: str | None
