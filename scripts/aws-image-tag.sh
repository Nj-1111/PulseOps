#!/usr/bin/env bash
# Writes into overlays/aws the ECR tag that CI built for your latest app commit.
# CI tags images "sha-<first 12 chars of the commit>" (workflow: .github/workflows/images.yml).
set -euo pipefail
cd "$(dirname "$0")/.."

REGION="${AWS_REGION:-ap-southeast-2}"
FILE=platform/k8s/overlays/aws/kustomization.yaml

# The workflow only runs for commits that touch these paths, so look at the last such commit.
commit=$(git log -1 --format=%H -- apps ai-engine shared docs/runbooks constraints.txt)
tag="sha-${commit:0:12}"
echo "latest app commit: ${commit:0:12}  ->  expected image tag: $tag"

for repo in pulseops-api pulseops-worker pulseops-demo; do
  if ! aws ecr describe-images --region "$REGION" --repository-name "$repo" \
        --image-ids imageTag="$tag" >/dev/null 2>&1; then
    echo "MISSING: $repo:$tag is not in ECR."
    echo "  Did you git push? Check GitHub > Actions > images, or run that workflow manually."
    exit 1
  fi
  echo "  found $repo:$tag"
done

sed -i "s/newTag: .*/newTag: $tag/" "$FILE"
echo "updated $FILE. Now: git add -A && git commit -m 'aws overlay: use $tag' && git push"
