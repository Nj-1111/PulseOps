# Argo Rollouts: canary releases with automatic rollback

## The idea
A normal Kubernetes Deployment replaces all pods with the new version in a rolling update. If the new
version is broken, users see errors until a human notices. A **canary** release sends the new version to
a small part of the traffic first, checks it, and only then continues. If the check fails, the release is
stopped and the old version stays.

## Parts
| Part | What it does here |
|---|---|
| Argo Rollouts controller | runs the canary steps (installed with Helm in namespace `argo-rollouts`) |
| `Rollout` (demo-shop) | like a Deployment, plus `strategy.canary.steps` |
| Services `demo-shop` / `demo-shop-canary` | stable pods / new pods only |
| `AnalysisTemplate` canary-error-rate | a Job that sends 20 requests to the canary service, 3 times; more than 2 server errors in a run = fail |
| Headless service `demo-shop-headless` | lets Prometheus scrape every pod separately (DNS service discovery) |

Steps in this project: 25% (1 of 4 pods) -> analysis -> 50% -> pause 20s -> 100%.

## Setup order (important)
The Rollout CRD must exist before the app that uses it is applied.

    make rollouts-install                 # controller + dashboard
    kubectl get pods -n argo-rollouts     # both Running
    # then let Argo CD sync pulseops (git push first), or: make k8s-apply

Because demo-shop was a Deployment before, a manual `make k8s-apply` leaves the old Deployment behind:

    kubectl delete deployment demo-shop -n pulseops --ignore-not-found

(With Argo CD `prune: true` it is removed for you.) Also re-apply the Argo CD app once so it picks up
`ignoreDifferences`:  `make argocd-app`.

## Watch a release
    make rollouts-ui                      # http://localhost:3100 , choose namespace pulseops
    kubectl get rollout demo-shop -n pulseops -w
    kubectl get pods -n pulseops -l app=demo-shop -w
    kubectl get analysisrun -n pulseops

## Experiment 1: good release
Open `platform/k8s/overlays/dev/kustomization.yaml`, uncomment block **2) GOOD release**, then:

    git add -A && git commit -m "demo: good release" && git push

Argo CD applies it. The Rollout creates 1 new pod, runs the analysis (about 30 s), goes to 50%, pauses,
then replaces all pods. Final status: `Healthy`.

## Experiment 2: bad release (the interesting one)
Comment block 2 again, uncomment block **1) BAD release** (`ERROR_RATE=0.5`), commit and push.
The new pod fails about half of its requests, so the analysis fails and the Rollout becomes **Degraded /
aborted** and scales the new pod back down. Users stayed on the 3 stable pods the whole time.
Look at the failure reason:

    kubectl describe analysisrun -n pulseops $(kubectl get analysisrun -n pulseops -o name | tail -1)
    kubectl logs -n pulseops -l job-name --tail=5     # "canary failures: N of 20"

Then fix it in git: comment block 1, commit, push. The Rollout moves back to a healthy state.

## Questions to think about
1. Why does the new pod get only 25% of traffic with 4 replicas? (Service spreads over ready pods.)
2. Why is a failed analysis safer than watching dashboards? (It happens in seconds and without a human.)
3. What does the Prometheus alert do during a bad canary? (1 pod in 4 at 50% errors is about 12%, so
   the 5% alert can still fire. That is a link between the release system and the incident system.)
4. What would you change to make the check stricter or faster? (`count`, `interval`, the 2-failures limit.)

## Notes and limits
- This canary uses replica counts for the traffic split (no ingress or service mesh), so the split is
  approximate. With an ingress controller or a mesh Rollouts can do exact percentages.
- `make k8s-fault-on` now hits random pods. It sends the setting 16 times to cover all 4 pods.
- The worker reads logs through the stable service, so it sees one random pod's log buffer.
- Pod count went from 1 to 4 for demo-shop. On a small laptop check memory with `free -h`.
