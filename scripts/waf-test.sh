#!/usr/bin/env bash
# Tries each protection layer against the public ALB address.   usage: bash scripts/waf-test.sh http://<alb-dns>
#   1  public read works                       -> 200
#   2  POST /incidents blocked by WAF          -> 403
#   3  approve with a wrong token, 15 times    -> 401 x10, then 429 from the API's own rate limiter
#   4  burst of GET /health/live               -> 200s, then 403 from the WAF rate rule (it may lag ~1 minute)
set -uo pipefail
URL="${1:?usage: $0 http://<alb-dns>}"
BURST="${BURST:-400}"

code() { curl -s -o /dev/null -w '%{http_code}' --max-time 10 "$@"; }
hist() { sort | uniq -c | awk '{printf "%s x%s  ", $2, $1} END {print ""}'; }

echo "1) GET /health/live                 -> $(code "$URL/health/live")   (expect 200)"
echo "2) POST /incidents (write, public)  -> $(code -X POST "$URL/incidents" -H 'content-type: application/json' -d '{}')   (expect 403 from WAF)"

echo "3) approve with a WRONG token, 15 requests (expect 401 for the first 10, then 429):"
id=$(python3 -c 'import uuid; print(uuid.uuid4())')
for i in $(seq 1 15); do
  code -X POST "$URL/actions/$id/approve" -H 'X-Operator-Token: wrong' \
       -H 'content-type: application/json' -d '{"operator":"waf-test"}'; echo
done | hist

echo "4) burst: $BURST requests to /health/live (WAF general limit applies after the limit is exceeded)"
for i in $(seq 1 "$BURST"); do code "$URL/health/live"; echo; done | hist
echo "   waiting 60 s for the WAF to catch up, then 20 more requests..."
sleep 60
for i in $(seq 1 20); do code "$URL/health/live"; echo; done | hist
echo "403 in the last line = the WAF rate rule is blocking your IP. It lifts itself once your rate drops under the limit."
