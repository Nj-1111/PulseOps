# Runbook: Dependency failure

## Symptoms
Errors mention connection refused, connection pool exhaustion or timeouts connecting to a database,
cache or another service. Error ratio rises and latency is often high because calls wait for
timeouts.

## Diagnosis
Check the health of the dependency first: is the database up, is it accepting connections, is the
connection pool saturated. Confirm the application itself is healthy by testing a request that
does not use the dependency.

## Safe actions
Do not restart the application, because the fault is outside it. Restore or fail over the
dependency, then verify the application recovers on its own. Reducing traffic can protect the
dependency while it recovers.

## Escalation
Escalate to the owner of the dependency immediately. Page the data platform team for database
outages.
