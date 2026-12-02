# Runbook: High latency

## Symptoms
P95 latency rises above 500 ms while the error rate stays low. Logs show slow request warnings.
Requests succeed but take longer than the normal baseline.

## Diagnosis
Check request rate against capacity. Look at slow traces for a slow dependency or a slow query.
If latency started right after a release, treat it as a deployment problem instead.

## Safe actions
Scale the deployment up within its approved minimum and maximum replica range. Do not restart
pods because that adds load and makes slow requests worse.

## Escalation
Escalate to the service owner if latency stays high after scaling for fifteen minutes.
