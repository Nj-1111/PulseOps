.PHONY: up down migrate api demo worker web test lint fmt ingest investigate eval \
	fault-on fault-off traffic \
	kind-up kind-down lock images k8s-apply k8s-status k8s-fault-on k8s-fault-off k8s-traffic \
	tf-init tf-plan tf-apply tf-destroy net-init net-plan net-apply net-destroy eks-init eks-plan eks-apply eks-destroy eks-kubeconfig aws-image-tag argocd-app-aws aws-forward \
	edge-init edge-plan edge-apply edge-destroy lbc-install aws-edge-config edge-url waf-test aws-teardown-prep \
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

# --- AWS network (VPC, subnets, NAT). Extra options: make net-apply NET_ARGS="-var enable_nat=false" ---
NET_DIR := infrastructure/terraform/network
NET_ARGS ?=

net-init:
	terraform -chdir=$(NET_DIR) init

net-plan:
	terraform -chdir=$(NET_DIR) plan $(NET_ARGS)

net-apply:
	terraform -chdir=$(NET_DIR) apply $(NET_ARGS)

net-destroy:
	terraform -chdir=$(NET_DIR) destroy $(NET_ARGS)

# --- AWS EKS cluster (needs the network stack applied first) ---
EKS_DIR := infrastructure/terraform/eks
EKS_ARGS ?=

eks-init:
	terraform -chdir=$(EKS_DIR) init

eks-plan:
	terraform -chdir=$(EKS_DIR) plan $(EKS_ARGS)

eks-apply:
	terraform -chdir=$(EKS_DIR) apply $(EKS_ARGS)

eks-destroy:
	terraform -chdir=$(EKS_DIR) destroy $(EKS_ARGS)

# Point kubectl at EKS. kubectl then has TWO contexts: kind-pulseops (local) and pulseops-eks (AWS).
# Every `kubectl ...` and `make k8s-*` command goes to the CURRENT context, so check it first.
eks-kubeconfig:
	aws eks update-kubeconfig --region ap-southeast-2 --name pulseops-eks --alias pulseops-eks

# --- PulseOps on EKS (run with kubectl pointing at EKS: kubectl config use-context pulseops-eks) ---
aws-image-tag:
	bash scripts/aws-image-tag.sh

argocd-app-aws:
	kubectl apply -f platform/argocd/application-pulseops-aws.yaml

# Same local ports as kind (18000 api, 18001 demo-shop, 13000 Grafana, 19090 Prometheus, 19093 Alertmanager).
aws-forward:
	bash scripts/aws-forward.sh

# --- ALB + WAF + rate limiting (Terraform stack "edge", needs network + eks applied) ---
# Extra options: make edge-apply EDGE_ARGS="-var waf_mode=count"
EDGE_DIR := infrastructure/terraform/edge
EDGE_ARGS ?=

edge-init:
	terraform -chdir=$(EDGE_DIR) init

edge-plan:
	terraform -chdir=$(EDGE_DIR) plan $(EDGE_ARGS)

edge-apply:
	terraform -chdir=$(EDGE_DIR) apply $(EDGE_ARGS)

edge-destroy:
	terraform -chdir=$(EDGE_DIR) destroy $(EDGE_ARGS)

lbc-install:
	bash scripts/lbc-install.sh

aws-edge-config:
	bash scripts/aws-edge-config.sh

edge-url:
	bash scripts/edge-url.sh

# usage: make waf-test URL=http://<alb-dns>
waf-test:
	bash scripts/waf-test.sh $(URL)

# Run BEFORE destroying anything: removes the ALB that the controller created.
aws-teardown-prep:
	bash scripts/aws-teardown-prep.sh

# --- Argo Rollouts (canary releases). Install this BEFORE the pulseops Argo CD app syncs. ---
rollouts-install:
	helm repo add argo https://argoproj.github.io/argo-helm
	helm repo update
	helm upgrade --install argo-rollouts argo/argo-rollouts -n argo-rollouts --create-namespace \
		-f platform/rollouts/values.yaml

rollouts-ui:
	kubectl -n argo-rollouts port-forward svc/argo-rollouts-dashboard 3100:3100
