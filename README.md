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

## AI engine (Phase 2)

```bash
pip install -r ai-engine/requirements.txt
make migrate                    # adds the document_chunks (pgvector) table
make ingest                     # embeds docs/runbooks/*.md (first run downloads a ~130 MB model)
make eval                       # scores the investigation graph on 8 synthetic incidents
make investigate                # investigates the live demo service (needs `make up` + `make demo`)
```

LLM provider is chosen in `.env` (`LLM_PROVIDER=fake|anthropic|openai_compat`). The default `fake`
provider costs nothing and only tests the plumbing; use a real model to measure real quality.
Prometheus runs in Docker on http://localhost:9090 and scrapes the demo service.

## Alerts to incidents to AI investigation (Phase 3)

```
demo service --metrics--> Prometheus --alert--> Alertmanager --webhook--> API
   API: create incident (idempotent) -> publish to queue (SQS / ElasticMQ, with DLQ)
   worker: receive -> LangGraph investigation -> save result -> delete message
   dashboard: shows status + AI summary
```

Run each in its own terminal (venv active): `make api`, `make demo`, `make worker`, `make web`.
Then trigger the whole chain:

```bash
make fault-on        # demo service starts returning 500s
make traffic         # ~4 minutes of steady requests (run in another terminal)
# wait ~1-2 minutes: Prometheus fires HighErrorRate -> Alertmanager -> API -> queue -> worker
# open http://localhost:3000  (reload) - the incident appears with an AI summary
make fault-off
```

Useful URLs: Prometheus http://localhost:9090/alerts, Alertmanager http://localhost:9093,
ElasticMQ UI http://localhost:9325, API docs http://localhost:8000/docs.

Reliability behaviour worth knowing: duplicate alerts never create duplicate incidents; if the queue
is down the webhook returns 503 so Alertmanager retries; the worker deletes a message only after
success, retries with backoff, and after 3 failed attempts the queue moves it to the dead-letter queue.

## CI

`.github/workflows/ci.yml`: ruff, migrations, unit + integration tests (Postgres service), AI eval
gate, frontend build, Docker builds with a Trivy scan and SBOM. `codeql.yml` runs CodeQL.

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
