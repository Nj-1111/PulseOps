#!/usr/bin/env bash
# Writes the WAF web ACL ARN (from Terraform) into the Ingress manifest. Argo CD reads Git, so commit + push after.
set -euo pipefail
cd "$(dirname "$0")/.."
FILE=platform/k8s/overlays/aws/ingress.yaml
ARN=$(terraform -chdir=infrastructure/terraform/edge output -raw waf_acl_arn)
sed -i "s|alb.ingress.kubernetes.io/wafv2-acl-arn: .*|alb.ingress.kubernetes.io/wafv2-acl-arn: $ARN|" "$FILE"
echo "WAF ACL: $ARN"
echo "updated $FILE. Now: git add -A && git commit -m 'aws edge: attach WAF to the ingress' && git push"
