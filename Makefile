.PHONY: up down migrate api demo worker web test lint fmt ingest investigate eval \
	fault-on fault-off traffic \
	kind-up kind-down lock images k8s-apply k8s-status k8s-fault-on k8s-fault-off k8s-traffic \
	tf-init tf-plan tf-apply tf-destroy \
	rollouts-install rollouts-ui actions-pending \
	argocd-install argocd-password argocd-ui argocd-app

up:
	docker compose up -d

down:
	docker compose down

migrate:
	cd apps/api && alembic upgrade head

api:
	cd apps/api && PYTHONPATH=../../shared uvicorn app.main:app --reload --port 8000

demo:
	cd apps/demo-service && uvicorn shop.main:app --reload --port 8001

worker:
	cd apps/worker && PYTHONPATH=../../shared:../../ai-engine python -m worker.main

web:
	cd apps/frontend && npm run dev

test:
	pytest -q

lint:
	ruff check . && ruff format --check .

fmt:
	ruff check --fix . && ruff format .

ingest:
	cd ai-engine && python -m pulseops_ai.cli ingest

investigate:
	cd ai-engine && python -m pulseops_ai.cli investigate --service demo-shop

eval:
	cd ai-engine && python -m pulseops_ai.cli eval

# --- end-to-end demo helpers ---
fault-on:
	curl -s -X POST localhost:8001/admin/faults -H 'content-type: application/json' \
		-d '{"error_rate":0.5,"latency_ms":0}'; echo

fault-off:
	curl -s -X POST localhost:8001/admin/faults -H 'content-type: application/json' \
		-d '{"error_rate":0,"latency_ms":0}'; echo

traffic:
	bash scripts/traffic.sh 240

# --- Phase 4: Kubernetes (kind) + Argo CD. Pehle `docker compose down` karo (RAM bachane ke liye). ---
ARGO_CHART_VERSION ?=# optional pin: make argocd-install ARGO_CHART_VERSION=x.y.z

kind-up:
	kind create cluster --config platform/kind/kind-config.yaml
	kubectl cluster-info --context kind-pulseops

kind-down:
	kind delete cluster --name pulseops

# constraints.txt = tumhare WORKING venv ke exact versions. Docker build ko wahi versions milte hain,
# warna pip naye packages ke beech backtrack karke atak jaata hai.
lock:
	pip freeze --exclude-editable > constraints.txt
	@wc -l constraints.txt

images:
	bash scripts/phase4-images.sh

# Manual (Argo CD ke bina) deploy. Job immutable hota hai, isliye purana migrate Job pehle hata do.
k8s-apply:
	kubectl delete job migrate -n pulseops --ignore-not-found
	kubectl apply -k platform/k8s/overlays/dev

k8s-status:
	kubectl get pods,svc,pvc -n pulseops

# demo-shop has several pods now; requests reach a random pod, so send the setting several times.
k8s-fault-on:
	for i in $$(seq 1 16); do curl -s -o /dev/null -X POST localhost:18001/admin/faults \
		-H 'content-type: application/json' -d '{"error_rate":0.5,"latency_ms":0}'; done; echo done

k8s-fault-off:
	for i in $$(seq 1 16); do curl -s -o /dev/null -X POST localhost:18001/admin/faults \
		-H 'content-type: application/json' -d '{"error_rate":0,"latency_ms":0}'; done; echo done

k8s-traffic:
	DEMO_URL=http://localhost:18001 bash scripts/traffic.sh 240

# Remediation proposals waiting for a human decision. Then:
#   bash scripts/actions.sh approve <action-id>      (or: reject)
actions-pending:
	bash scripts/actions.sh pending

argocd-install:
	helm repo add argo https://argoproj.github.io/argo-helm
	helm repo update
	helm upgrade --install argocd argo/argo-cd -n argocd --create-namespace \
		-f platform/argocd/values.yaml $(if $(ARGO_CHART_VERSION),--version $(ARGO_CHART_VERSION))

argocd-password:
	@kubectl -n argocd get secret argocd-initial-admin-secret -o jsonpath='{.data.password}' | base64 -d; echo

argocd-ui:
	kubectl -n argocd port-forward svc/argocd-server 8080:80

argocd-app:
	kubectl apply -f platform/argocd/application-pulseops.yaml

# --- AWS foundation (Terraform): ECR + SQS + GitHub OIDC ---
TF_DIR := infrastructure/terraform/foundation

tf-init:
	terraform -chdir=$(TF_DIR) init

tf-plan:
	terraform -chdir=$(TF_DIR) plan

tf-apply:
	terraform -chdir=$(TF_DIR) apply

tf-destroy:
	terraform -chdir=$(TF_DIR) destroy

# --- Argo Rollouts (canary releases). Install this BEFORE the pulseops Argo CD app syncs. ---
rollouts-install:
	helm repo add argo https://argoproj.github.io/argo-helm
	helm repo update
	helm upgrade --install argo-rollouts argo/argo-rollouts -n argo-rollouts --create-namespace \
		-f platform/rollouts/values.yaml

rollouts-ui:
	kubectl -n argo-rollouts port-forward svc/argo-rollouts-dashboard 3100:3100
