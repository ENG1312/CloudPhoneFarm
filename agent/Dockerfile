# Build context: repository root.
#
# Containerised host agent. Works best on Redroid hosts (it uses the host Docker
# daemon through /var/run/docker.sock). For Android-SDK / AVD hosts prefer the
# native install (scripts/install-agent.sh) because the emulator needs the SDK.
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1
RUN apt-get update \
    && apt-get install -y --no-install-recommends adb ca-certificates \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY runtime /app/runtime
COPY agent/requirements.txt /app/agent/requirements.txt
RUN pip install --no-cache-dir /app/runtime -r /app/agent/requirements.txt
COPY agent /app/agent
WORKDIR /app/agent
EXPOSE 9100
CMD ["uvicorn", "cpf_agent.main:app", "--host", "0.0.0.0", "--port", "9100"]
