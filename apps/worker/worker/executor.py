"""Executes an APPROVED remediation action against Kubernetes.

Safety layers (each one alone would already stop most mistakes):
  1. only two actions exist (SUPPORTED_ACTIONS); anything else is refused
  2. the target is the incident's service name, checked against a strict pattern
  3. the namespace is the pod's own namespace, never taken from the incident
  4. RBAC (platform/k8s/base/rbac.yaml) lets the worker patch ONLY the demo-shop Rollout
  5. REMEDIATION_MODE=dry-run (the default in code) only describes what it would do
  6. the worker calls this only after the action reached 'approved' in the database
"""

import json
import os
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

import httpx

SUPPORTED_ACTIONS = ("abort_rollout", "restart_workload")
_SERVICE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SA_DIR = Path("/var/run/secrets/kubernetes.io/serviceaccount")
_MERGE_PATCH = "application/merge-patch+json"


class Executor(Protocol):
    def execute(self, action: str, service: str) -> str: ...


def plan(
    action: str, service: str, namespace: str, now: datetime | None = None
) -> tuple[str, dict]:
    """Return (API path, merge-patch body) for an action. Pure function: easy to test."""
    if action not in SUPPORTED_ACTIONS:
        raise ValueError(f"action {action!r} cannot be executed automatically")
    if not _SERVICE_RE.match(service):
        raise ValueError(f"invalid service name: {service!r}")
    path = f"/apis/argoproj.io/v1alpha1/namespaces/{namespace}/rollouts/{service}"
    if action == "abort_rollout":
        # Same patch the `kubectl argo rollouts abort` command sends.
        return path, {"status": {"abort": True}}
    stamp = (now or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")
    return path, {"spec": {"restartAt": stamp}}  # Rollouts restarts pods gradually from this time


class DryRunExecutor:
    """Touches nothing. Lets the whole approval flow be tried without any cluster access."""

    def __init__(self, namespace: str = "<namespace>"):
        self._namespace = namespace

    def execute(self, action: str, service: str) -> str:
        path, body = plan(action, service, self._namespace)
        return f"[dry-run] would PATCH {path} with {json.dumps(body)}"


class KubernetesExecutor:
    def __init__(
        self,
        base_url: str = "https://kubernetes.default.svc",
        namespace: str | None = None,
        token: str | None = None,
        ca_path: str | None = None,
        timeout: float = 10.0,
        transport: httpx.BaseTransport | None = None,
        now: Callable[[], datetime] | None = None,
    ):
        self._namespace = namespace or (_SA_DIR / "namespace").read_text().strip()
        token = token or (_SA_DIR / "token").read_text().strip()
        kwargs: dict = {
            "base_url": base_url.rstrip("/"),
            "headers": {"Authorization": f"Bearer {token}"},
            "timeout": timeout,
        }
        if transport is not None:
            kwargs["transport"] = transport
        else:
            kwargs["verify"] = ca_path or str(_SA_DIR / "ca.crt")
        self._http = httpx.Client(**kwargs)
        self._now = now or (lambda: datetime.now(UTC))

    def execute(self, action: str, service: str) -> str:
        path, body = plan(action, service, self._namespace, self._now())
        # Look first: refuse (clearly) if the target does not exist.
        current = self._http.get(path)
        if current.status_code == 404:
            raise LookupError(f"rollout {service!r} not found in namespace {self._namespace!r}")
        current.raise_for_status()
        phase = current.json().get("status", {}).get("phase", "Unknown")

        resp = self._http.patch(
            path, content=json.dumps(body), headers={"Content-Type": _MERGE_PATCH}
        )
        resp.raise_for_status()
        return f"patched rollout/{service} ({action}); phase before: {phase}"


def build_executor() -> Executor:
    """REMEDIATION_MODE=live talks to Kubernetes; anything else is a dry run."""
    if os.getenv("REMEDIATION_MODE", "dry-run") == "live":
        return KubernetesExecutor()
    return DryRunExecutor()
