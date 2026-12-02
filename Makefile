.PHONY: up down migrate api demo web test lint fmt ingest investigate eval

up:
	docker compose up -d

down:
	docker compose down

migrate:
	cd apps/api && alembic upgrade head

api:
	cd apps/api && uvicorn app.main:app --reload --port 8000

demo:
	cd apps/demo-service && uvicorn shop.main:app --reload --port 8001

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
