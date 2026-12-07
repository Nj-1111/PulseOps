"""Read-only deployment history, taken from Argo Rollouts objects in the Kubernetes API.

The investigator asks: "did a release happen just before the errors started, and how did it go?"
For demo-shop, every release is a revision of an Argo Rollout:
  * each revision is a ReplicaSet (it has a creation time and an image)
  * each canary check is an AnalysisRun (Successful / Failed)
We turn these into small dicts such as
  {"version": "revision 3 (pulseops-demo:0.1.0)", "deployed_minutes_ago": 12,
   "author": "argo-rollouts", "analysis": "Failed", "rollout_status": "Degraded (aborted)"}
This is evidence only. Nothing here changes the cluster (the RBAC role allows get/list only).
"""

import os
import re
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import httpx

_SERVICE_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_SA_DIR = Path("/var/run/secrets/kubernetes.io/serviceaccount")
_REVISION_ANNOTATION = "rollout.argoproj.io/revision"


def _parse_time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


class KubernetesRolloutHistory:
    def __init__(
        self,
        base_url: str = "https://kubernetes.default.svc",
        namespace: str | None = None,
        token: str | None = None,
        ca_path: str | None = None,
        timeout: float = 5.0,
        transport: httpx.BaseTransport | None = None,
        now: Callable[[], datetime] | None = None,
    ):
        self._namespace = namespace or (_SA_DIR / "namespace").read_text().strip()
        token = token or (_SA_DIR / "token").read_text().strip()
        verify = ca_path or str(_SA_DIR / "ca.crt")
        kwargs: dict = {
            "base_url": base_url.rstrip("/"),
            "headers": {"Authorization": f"Bearer {token}"},
            "timeout": timeout,
        }
        if transport is not None:
            kwargs["transport"] = transport  # tests: no real TLS
        else:
            kwargs["verify"] = verify
        self._http = httpx.Client(**kwargs)
        self._now = now or (lambda: datetime.now(UTC))

    def _get(self, path: str, params: dict | None = None, allow_404: bool = False) -> dict | None:
        resp = self._http.get(path, params=params)
        if resp.status_code == 404 and allow_404:
            return None
        resp.raise_for_status()
        return resp.json()

    def fetch(self, service: str, limit: int = 5) -> list[dict]:
        if not _SERVICE_RE.match(service):
            raise ValueError(f"invalid service name: {service!r}")
        ns = self._namespace
        rollout = self._get(
            f"/apis/argoproj.io/v1alpha1/namespaces/{ns}/rollouts/{service}", allow_404=True
        )
        if rollout is None:  # this service is not deployed with a Rollout: nothing to report
            return []
        replicasets = self._get(
            f"/apis/apps/v1/namespaces/{ns}/replicasets", {"labelSelector": f"app={service}"}
        )
        runs = self._get(f"/apis/argoproj.io/v1alpha1/namespaces/{ns}/analysisruns")

        entries = []
        now = self._now()
        for rs in (replicasets or {}).get("items", []):
            meta = rs.get("metadata", {})
            revision = (meta.get("annotations") or {}).get(_REVISION_ANNOTATION)
            if revision is None or not str(revision).isdigit():
                continue
            pod_hash = (meta.get("labels") or {}).get("rollouts-pod-template-hash", "")
            image = "unknown"
            pod_spec = rs.get("spec", {}).get("template", {}).get("spec", {})
            containers = pod_spec.get("containers", [])
            if containers:
                image = containers[0].get("image", "unknown")
            phases = sorted(
                (r["metadata"]["name"], r.get("status", {}).get("phase", "Unknown"))
                for r in (runs or {}).get("items", [])
                if pod_hash and r["metadata"]["name"].startswith(f"{service}-{pod_hash}-")
            )
            age = now - _parse_time(meta["creationTimestamp"])
            minutes = max(0, int(age.total_seconds() // 60))
            entries.append(
                {
                    "version": f"revision {revision} ({image})",
                    "deployed_minutes_ago": minutes,
                    "author": "argo-rollouts",
                    "analysis": phases[-1][1] if phases else "none",
                    "_rev": int(revision),
                }
            )
        entries.sort(key=lambda e: e["_rev"], reverse=True)
        status = rollout.get("status", {})
        if entries:  # the status line belongs to the newest revision
            phase = status.get("phase", "Unknown")
            entries[0]["rollout_status"] = f"{phase} (aborted)" if status.get("abort") else phase
        for e in entries:
            del e["_rev"]
        return entries[:limit]


def build_deployment_source() -> Callable[[str], list[dict]]:
    """DEPLOYMENTS_SOURCE=kubernetes reads Rollout history; anything else means "no data"."""
    if os.getenv("DEPLOYMENTS_SOURCE", "none") == "kubernetes":
        return KubernetesRolloutHistory().fetch
    return lambda _service: []
