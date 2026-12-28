# Build context: repository root (see docker-compose.yml)
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

COPY runtime /app/runtime
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir /app/runtime -r /app/backend/requirements.txt

COPY backend /app/backend
RUN mkdir -p /data /tmp/cpf-logs && useradd --create-home --uid 10001 cpf && chown -R cpf:cpf /data /tmp/cpf-logs /app
USER cpf

WORKDIR /app/backend
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=5s --start-period=15s --retries=5 \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health',timeout=4)" || exit 1
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
