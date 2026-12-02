# Runbook: Resource exhaustion

## Symptoms
Containers are OOMKilled or restart repeatedly, logs mention out of memory, CPU throttling or
memory limit. Errors and latency rise together and pods show a growing restart count.

## Diagnosis
Check memory and CPU usage against requests and limits. Look for a memory leak (usage that only
climbs) or a traffic spike that needs more capacity.

## Safe actions
Scale the deployment up within the approved replica range to spread load. A restart clears a leak
temporarily but does not fix it. Raising limits needs a reviewed change in the GitOps repository.

## Escalation
Escalate to the service owner if restarts continue after scaling, because that points to a leak.
