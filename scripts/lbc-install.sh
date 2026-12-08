#!/usr/bin/env bash
# Installs the AWS Load Balancer Controller on EKS with the IAM role Terraform created (stack: edge).
set -euo pipefail
cd "$(dirname "$0")/.."

ctx=$(kubectl config current-context)
case "$ctx" in *eks*) ;; *) echo "kubectl context is '$ctx', not EKS. Run: kubectl config use-context pulseops-eks"; exit 1 ;; esac

TF="terraform -chdir=infrastructure/terraform/edge"
ROLE=$($TF output -raw lbc_role_arn)
VPC=$($TF output -raw vpc_id)
REGION=$($TF output -raw region)
CLUSTER=$($TF output -raw cluster_name)
echo "role=$ROLE vpc=$VPC region=$REGION cluster=$CLUSTER"

helm repo add eks https://aws.github.io/eks-charts >/dev/null 2>&1 || true
helm repo update >/dev/null
helm upgrade --install aws-load-balancer-controller eks/aws-load-balancer-controller \
  -n kube-system \
  --set clusterName="$CLUSTER" \
  --set region="$REGION" \
  --set vpcId="$VPC" \
  --set serviceAccount.create=true \
  --set serviceAccount.name=aws-load-balancer-controller \
  --set "serviceAccount.annotations.eks\.amazonaws\.com/role-arn=$ROLE"

kubectl -n kube-system rollout status deploy/aws-load-balancer-controller --timeout=240s
echo "controller is running."
