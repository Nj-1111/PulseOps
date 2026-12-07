#!/usr/bin/env bash
# Operator helper for approval-gated remediation.
#   bash scripts/actions.sh pending              proposals waiting for a decision
#   bash scripts/actions.sh approve <action-id>  approve (the worker then executes it)
#   bash scripts/actions.sh reject  <action-id>  reject (it can never run)
#   bash scripts/actions.sh show    <action-id>  one action's current status and result
#   bash scripts/actions.sh audit   <incident-id>  who did what, in order
set -euo pipefail

export API="${API_URL:-http://localhost:18000}"
TOKEN="${OPERATOR_TOKEN:-dev-operator}"
WHO="${OPERATOR:-${USER:-operator}}"
cmd="${1:-}"; arg="${2:-}"

# Walk the 20 newest incidents and call back with (incident, action) for every action.
walk() {
  python3 - "$@" <<'PY'
import json, os, sys, urllib.request

api = os.environ["API"]
mode, wanted = sys.argv[1], (sys.argv[2] if len(sys.argv) > 2 else "")


def get(path):
    return json.load(urllib.request.urlopen(api + path))


found = False
for inc in get("/incidents")[:20]:
    for a in get(f"/incidents/{inc['id']}/actions"):
        if mode == "pending" and a["status"] == "pending_approval":
            found = True
            print(f"action {a['id']}")
            print(f"  {a['action']} on {inc['service_name']} (incident {inc['id']})")
            print(f"  expires {a['expires_at']}")
            print(f"  {inc['summary'] or ''}\n")
        if mode == "show" and a["id"] == wanted:
            print(json.dumps(a, indent=2))
            sys.exit(0)
if mode == "pending" and not found:
    print("no proposals waiting for approval")
if mode == "show":
    print("action not found")
    sys.exit(1)
PY
}

case "$cmd" in
  pending) walk pending ;;
  show)
    [ -n "$arg" ] || { echo "usage: $0 show <action-id>"; exit 1; }
    walk show "$arg" ;;
  approve|reject)
    [ -n "$arg" ] || { echo "usage: $0 $cmd <action-id>"; exit 1; }
    curl -sS -X POST "$API/actions/$arg/$cmd" \
      -H "X-Operator-Token: $TOKEN" -H 'content-type: application/json' \
      -d "{\"operator\":\"$WHO\",\"note\":\"via scripts/actions.sh\"}" | python3 -m json.tool ;;
  audit)
    [ -n "$arg" ] || { echo "usage: $0 audit <incident-id>"; exit 1; }
    curl -fsS "$API/incidents/$arg/audit" | python3 -c '
import json, sys
for e in json.load(sys.stdin):
    print(e["created_at"], e["actor"].ljust(8), e["event"].ljust(18), e["detail"] or "")
' ;;
  *) sed -n 2,8p "$0"; exit 1 ;;
esac
