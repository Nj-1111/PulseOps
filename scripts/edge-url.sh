#!/usr/bin/env bash
# Prints the public address of the ALB (it can take 2-4 minutes to appear after the Ingress is created).
set -euo pipefail
host=$(kubectl get ingress api -n pulseops -o jsonpath='{.status.loadBalancer.ingress[0].hostname}' 2>/dev/null || true)
if [ -z "$host" ]; then
  echo "no address yet. Check:  kubectl describe ingress api -n pulseops"
  exit 1
fi
echo "http://$host"
