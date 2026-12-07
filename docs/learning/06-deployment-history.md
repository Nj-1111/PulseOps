# Deployment history for the investigator

Before: the "deployments" evidence in every investigation was an empty list. The AI could see
metrics, logs and runbooks, but not whether a release had just happened.

Now: the worker reads **Argo Rollouts** objects from the Kubernetes API (read-only):
- each Rollout revision = a ReplicaSet (creation time, image)
- each canary check = an AnalysisRun (Successful / Failed), matched to its revision by name
- the Rollout status (Healthy / Degraded, aborted or not) on the newest revision

Evidence line example:

    {'version': 'revision 3 (pulseops-demo:0.1.0)', 'deployed_minutes_ago': 12, 'author': 'argo-rollouts',
     'analysis': 'Failed', 'rollout_status': 'Degraded (aborted)'}

## Pieces
| File | Role |
|---|---|
| `ai-engine/pulseops_ai/tools/deployments.py` | calls the Kubernetes API and builds the evidence |
| `platform/k8s/base/rbac.yaml` | ServiceAccount + Role (get/list only) + RoleBinding for the worker |
| `platform/k8s/base/worker.yaml` | the worker pod runs as that ServiceAccount |
| `DEPLOYMENTS_SOURCE=kubernetes` | switch in the ConfigMap; default is "no data" (laptop runs, tests) |

## Why RBAC matters
By default a pod can call almost nothing in the Kubernetes API. We give the worker its own identity and
only the verbs it needs (get, list) on only three resource types, in only one namespace. If the worker
were compromised it could read release history but not delete or change anything.

## Try it
1. Make a bad release (see 05-argo-rollouts.md, experiment 2) so a canary fails.
2. Generate an incident while the failed revision exists (make k8s-traffic & make k8s-fault-on).
3. `kubectl logs deploy/worker -n pulseops --tail=30`, then `curl -s localhost:18000/incidents`.
   The summary should now mention a bad deployment instead of a plain error spike, if the failed
   revision is recent (within about 30 minutes).
4. Check what the worker may do:
   `kubectl auth can-i list rollouts.argoproj.io -n pulseops --as=system:serviceaccount:pulseops:worker`  (yes)
   `kubectl auth can-i delete pods -n pulseops --as=system:serviceaccount:pulseops:worker`  (no)
