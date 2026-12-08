#!/usr/bin/env bash
# Port-forwards the EKS services to the SAME local ports the kind cluster used, so every existing
# command (make k8s-fault-on, scripts/traffic.sh, scripts/actions.sh, the Prometheus/Grafana URLs)
# works unchanged against EKS.   api 18000 | demo-shop 18001 | Grafana 13000 | Prometheus 19090 | Alertmanager 19093
# Stop with Ctrl+C. Needs kubectl pointing at EKS (kubectl config use-context pulseops-eks).
set -euo pipefail

ctx=$(kubectl config current-context)
case "$ctx" in
  *eks*) ;;
  *) echo "current kubectl context is '$ctx', not EKS. Run: kubectl config use-context pulseops-eks"; exit 1 ;;
esac

# The local kind cluster publishes the same ports on your laptop. Only one of them can own a port.
for port in 18000 18001 13000 19090 19093; do
  if ss -ltn 2>/dev/null | grep -q ":$port "; then
    echo "local port $port is already in use (probably the kind cluster)."
    echo "Stop kind's container first:  docker stop pulseops-control-plane   (start again later with: docker start pulseops-control-plane)"
    exit 1
  fi
done

pids=()
fwd() { # fwd <service> <local-port> <service-port>
  kubectl -n pulseops port-forward "svc/$1" "$2:$3" >/dev/null &
  pids+=($!)
  echo "  localhost:$2 -> $1:$3"
}
trap 'kill "${pids[@]}" 2>/dev/null' EXIT

echo "forwarding (context: $ctx)"
fwd api 18000 8000
fwd demo-shop 18001 8001
fwd grafana 13000 3000
fwd prometheus 19090 9090
fwd alertmanager 19093 9093
wait
