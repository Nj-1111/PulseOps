.PHONY: up down migrate api demo worker web test lint fmt ingest investigate eval \
	fault-on fault-off traffic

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
