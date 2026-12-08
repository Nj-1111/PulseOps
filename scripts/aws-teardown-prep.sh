#!/usr/bin/env bash
# The ALB is created by the in-cluster controller, NOT by Terraform. If it still exists when you destroy the
# VPC, the destroy hangs (its network interfaces live in your subnets). Delete the Ingress first and wait.
set -euo pipefail
cd "$(dirname "$0")/.."

ctx=$(kubectl config current-context)
case "$ctx" in *eks*) ;; *) echo "kubectl context is '$ctx', not EKS."; exit 1 ;; esac

echo "stopping Argo CD from recreating things..."
kubectl delete -f platform/argocd/application-pulseops-aws.yaml --ignore-not-found
echo "deleting the Ingress (the controller removes the ALB first)..."
kubectl delete ingress api -n pulseops --ignore-not-found --timeout=300s
echo "done. Now destroy in this order:  make edge-destroy && make eks-destroy && make net-destroy"
