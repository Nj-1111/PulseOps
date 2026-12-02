# PulseOps

Agentic AI SRE platform. See the architecture blueprint for the full plan.

## Quick start (local)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r apps/api/requirements.txt -r apps/demo-service/requirements.txt -r requirements-dev.txt
cp .env.example .env            # then fill in ANTHROPIC_API_KEY (never commit .env)

make up                         # Postgres (pgvector) + Redis
make migrate                    # create tables
make test                       # unit tests (integration tests auto-skip without DB)

make api                        # http://localhost:8000/docs
make demo                       # http://localhost:8001 (the monitored demo service)
make web                        # http://localhost:3000 (run `npm install` in apps/frontend first)
```

## Fault injection (demo service)

```bash
curl -X POST localhost:8001/admin/faults -H 'content-type: application/json' \
  -d '{"error_rate":0.5,"latency_ms":300}'
curl -X POST localhost:8001/admin/faults -H 'content-type: application/json' \
  -d '{"error_rate":0,"latency_ms":0}'    # reset
```

## Layout

- `apps/api` FastAPI incident API + Alembic migrations
- `apps/demo-service` monitored demo shop service (package `shop`)
- `apps/frontend` Next.js dashboard
- `ai-engine`, `shared`, `platform`, `observability` filled in later phases
- `infrastructure` local init scripts now, Terraform later
