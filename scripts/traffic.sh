#!/usr/bin/env bash
# Sends steady traffic to the demo service so Prometheus has data to alert on.
# Usage: bash scripts/traffic.sh [seconds]   (default 120)
DURATION="${1:-120}"
URL="${DEMO_URL:-http://localhost:8001}/orders"
end=$((SECONDS + DURATION))
echo "sending traffic to ${URL} for ${DURATION}s (Ctrl+C to stop)"
while [ "$SECONDS" -lt "$end" ]; do
  curl -s -o /dev/null "$URL"
  sleep 0.2
done
echo "done"
