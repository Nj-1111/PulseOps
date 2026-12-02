# Runbook: Elevated 5xx error rate

## Symptoms
The share of HTTP 5xx responses rises above 5% while latency is mostly normal. Logs show repeated
server errors on the same endpoint. No recent deployment and no dependency failures are visible.

## Diagnosis
Check which endpoints return 5xx and whether errors are evenly spread across pods. Look for a
single failing pod, a bad feature flag or an injected fault. Compare the error ratio to the
previous hour to see if it is a step change or a gradual rise.

## Safe actions
Restart a single unhealthy workload if only one pod is failing. If every pod fails, escalate
instead of restarting all of them. Never change cluster-wide settings during an error spike.

## Escalation
Escalate to the service owner if the error ratio stays above 5% for ten minutes after a restart.
