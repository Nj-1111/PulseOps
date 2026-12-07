# 07 - Approval-gated remediation: the AI proposes, a human decides

Until now PulseOps could only *say* "abort the rollout". Now it can *do* it, but only after a
person approves. This is the pattern real SRE/AIOps products use, because an AI that can change
production without a human is an incident waiting to happen.

## The flow

```
alert -> incident -> worker investigates -> proposal row  (status: pending_approval)
                                                |
                         operator: approve / reject  (API, needs X-Operator-Token)
                                                |
                      approved -> queue message "action.approved"
                                                |
        worker claims it (approved -> executing, atomic) -> patches the Rollout
                                                |
                                  succeeded | failed   (+ audit log at every step)
```

## States of a remediation action

| status | meaning |
|---|---|
| pending_approval | AI proposed it; nothing has happened |
| approved | a human said yes; queued for the worker |
| executing | the worker claimed it and is calling Kubernetes |
| succeeded / failed | finished; `result` holds what happened |
| rejected | a human said no; it can never run |
| expired | nobody decided within 30 minutes; the situation has probably changed |
| superseded | a newer investigation replaced this proposal |

## Ideas worth understanding

1. **Separation of duties.** The investigator (LLM) has no write access to anything. It only
   writes a proposal row. A different code path, the executor, acts, and only on `approved`.
2. **Atomic state change.** Approving is a single SQL `UPDATE ... WHERE status='pending_approval'`.
   If two people click at once, one UPDATE matches and the other gets HTTP 409. No locks needed.
3. **At-most-once side effects.** Queues deliver at-least-once, so a message can arrive twice.
   The worker "claims" the action (`approved -> executing`) in one UPDATE. The second delivery
   finds nothing to claim and does nothing. A failed execution is **not retried**: repeating
   a production change automatically is worse than asking a human to look.
4. **Least privilege (RBAC).** `remediation-executor` in `platform/k8s/base/rbac.yaml` allows
   only `patch` on the one Rollout named `demo-shop`. Even a bug in the worker cannot delete a
   pod, read a Secret, or touch another workload.
5. **Defence in depth.** Allowlist of two actions, service-name pattern check, namespace taken
   from the pod (never from the incident), `REMEDIATION_MODE=dry-run` switch.
6. **Audit log.** `audit_events` is append-only: proposed, approved, executing, succeeded. It
   answers "who changed production, when, and why".
7. **Expiry.** A proposal is a statement about *now*. After 30 minutes it is stale.

## What the two actions do

* `abort_rollout`: patches `status.abort=true` on the Rollout (the same patch as
  `kubectl argo rollouts abort`). The canary stops and traffic returns to the stable version.
* `restart_workload`: sets `spec.restartAt`; Argo Rollouts then replaces the pods gradually.

`scale_up` and `rollback_recommendation` stay advice only: no proposal is created for them.

## Operator commands

```
make actions-pending                              # what is waiting
bash scripts/actions.sh approve <action-id>
bash scripts/actions.sh reject  <action-id>
bash scripts/actions.sh show    <action-id>
bash scripts/actions.sh audit   <incident-id>
```

## Known limits (honest list)

* The operator name is typed by the caller. Real identity (login, SSO) comes later; the shared
  `X-Operator-Token` only proves "an operator".
* If the worker dies between `executing` and `succeeded`, the action stays `executing`. It will
  not run twice, but a human has to look.
* No dashboard buttons yet: this version is API + script only.
