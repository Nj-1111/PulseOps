# Build from the repo root:  docker build -f apps/api/Dockerfile -t pulseops-api .
FROM python:3.15-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv

COPY apps/api/requirements.txt /tmp/requirements.txt
COPY constraints.txt /tmp/constraints.txt
RUN pip install --no-cache-dir -c /tmp/constraints.txt -r /tmp/requirements.txt

COPY apps/api /srv/apps/api
COPY shared /srv/shared
ENV PYTHONPATH=/srv/apps/api:/srv/shared

RUN useradd --system --uid 10001 app && chown -R app /srv
USER app
WORKDIR /srv/apps/api
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
