# Runbook: Bad deployment

## Symptoms
Errors or latency start shortly after a new version is released. The canary or new ReplicaSet
shows worse metrics than the stable version. The timing lines up with a recent deployment.

## Diagnosis
Compare the new version against the stable version. Check the release time against the start of
the problem. Review what changed in the release.

## Safe actions
Abort the progressive rollout so traffic returns to the stable version. After that, create a
reviewed Git revert so GitOps does not redeploy the bad version. An abort and a Git revert are
separate steps, and both are needed.

## Escalation
Notify the author of the release and the service owner. Block further releases until the cause is
understood.
