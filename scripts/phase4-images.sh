#!/usr/bin/env bash
# Teeno app images build karo aur kind cluster ke andar load karo.
# Kyun load? kind ka node ek alag container hai; wo tumhare laptop ke Docker images nahi dekh sakta.
# `kind load docker-image` image ko node ke andar copy kar deta hai (registry ki zaroorat nahi).
set -euo pipefail

cd "$(dirname "$0")/.."
[ -f constraints.txt ] || { echo "constraints.txt missing: venv activate karke `make lock` chalao"; exit 1; }
TAG="${TAG:-0.2.0}"          # overlays/dev/kustomization.yaml ke newTag se match hona chahiye
CLUSTER="${CLUSTER:-pulseops}"

build() { # build <image-name> <dockerfile>
  echo ">> building $1:$TAG"
  docker build -q -f "$2" -t "$1:$TAG" .
}

build pulseops-api    apps/api/Dockerfile
build pulseops-worker apps/worker/Dockerfile
build pulseops-demo   apps/demo-service/Dockerfile

echo ">> loading images into kind cluster '$CLUSTER'"
kind load docker-image --name "$CLUSTER" \
  "pulseops-api:$TAG" "pulseops-worker:$TAG" "pulseops-demo:$TAG"
echo "done."
