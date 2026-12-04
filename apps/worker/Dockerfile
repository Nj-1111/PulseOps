# Build from the repo root:  docker build -f apps/worker/Dockerfile -t pulseops-worker .
FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv

COPY ai-engine/requirements.txt /tmp/ai-requirements.txt
COPY constraints.txt /tmp/constraints.txt
RUN pip install --no-cache-dir -c /tmp/constraints.txt -r /tmp/ai-requirements.txt boto3

# Same layout as the repo, so the worker finds docs/runbooks the same way as on your laptop.
COPY ai-engine /srv/ai-engine
COPY shared /srv/shared
COPY apps/worker /srv/apps/worker
COPY docs/runbooks /srv/docs/runbooks
ENV PYTHONPATH=/srv/apps/worker:/srv/ai-engine:/srv/shared

RUN useradd --system --uid 10001 --create-home app && chown -R app /srv
USER app
WORKDIR /srv/apps/worker
CMD ["python", "-m", "worker.main"]
