# Build from the repo root:  docker build -f apps/demo-service/Dockerfile -t pulseops-demo .
FROM python:3.14-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv

COPY apps/demo-service/requirements.txt /tmp/requirements.txt
COPY constraints.txt /tmp/constraints.txt
RUN pip install --no-cache-dir -c /tmp/constraints.txt -r /tmp/requirements.txt

COPY apps/demo-service /srv/apps/demo-service
ENV PYTHONPATH=/srv/apps/demo-service

RUN useradd --system --uid 10001 app && chown -R app /srv
USER app
WORKDIR /srv/apps/demo-service
EXPOSE 8001
CMD ["uvicorn", "shop.main:app", "--host", "0.0.0.0", "--port", "8001"]
