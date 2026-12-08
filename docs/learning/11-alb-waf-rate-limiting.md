# 11 - ALB + WAF + rate limiting: protecting the public edge

## Layers (outside to inside)

```
Internet
  │
  ▼
AWS WAF web ACL ── 1 block POST /incidents*        (policy: incident creation is internal)
  │               ── 2 rate limit /actions/*        (20 requests / 5 min / IP)
  │               ── 3 rate limit everything        (300 requests / 5 min / IP)
  │               ──10 AWS managed: common attacks
  │               ──20 AWS managed: bad IP reputation
  ▼
Application Load Balancer  (created by the AWS Load Balancer Controller from the Ingress)
  │  target-type ip: straight to pod IPs
  ▼
API pod ── 4 per-client limit on approve/reject (10 / minute, answers 429 + Retry-After)
        ── 5 operator token check
        ── 6 atomic state change in Postgres
```
Only `/health`, `/incidents` and `/actions` are routed. `/webhooks` is never published: Alertmanager reaches it
inside the cluster.

## Terms

| Term | Meaning |
|---|---|
| Ingress | Kubernetes object: "send outside traffic for these paths to this Service" |
| AWS Load Balancer Controller | pod that turns an Ingress (class `alb`) into a real ALB; its IAM role is created in Terraform (stack `edge`) |
| IRSA | the controller pod proves who it is with a ServiceAccount token that AWS trusts, so it gets the role with no stored keys |
| Web ACL | an ordered list of WAF rules attached to the ALB |
| Rate-based rule | counts requests per client IP over a trailing 5-minute window; blocks an IP while it is over the limit |
| Count mode | rules only count matches. `make edge-apply EDGE_ARGS="-var waf_mode=count"` to observe before enforcing |
| X-Forwarded-For | header where the ALB records the client's address. The ALB APPENDS, so only the right-most entry is trustworthy |

## Why two rate limiters

| | WAF rate rule | API limiter |
|---|---|---|
| Where | at the ALB, before your pods | inside the API |
| Window | 5 minutes, per IP | 1 minute, per client IP |
| Speed | approximate, can lag about a minute | immediate |
| Covers | traffic through the ALB only | everything that reaches the API |
| Cost of a blocked request | none for the pods | the pod still receives it |

The WAF keeps floods away from the pods. The API limiter is exact and still works when the WAF is bypassed.
It runs BEFORE the token check, so guessing the operator token is throttled too.

## Honest limits

* HTTP only. The operator token crosses the internet in clear text. Lab shortcut. Real fix: a domain + ACM
  certificate + HTTPS listener + redirect.
* The API limiter's counters live in one pod. With several API replicas, use a shared store (Redis).
* Anyone can READ /incidents. Real fix: authentication on reads (SSO).

## Tear down in this order

```
make aws-teardown-prep      # deletes the Ingress so the controller removes the ALB
make edge-destroy
make eks-destroy
make net-destroy
```
If the ALB still exists when the VPC is destroyed, the destroy hangs on its network interfaces. A WAF web ACL
also cannot be deleted while it is attached to a load balancer.
