FROM python:3.11-slim as builder

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"


COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt


FROM python:3.11-slim


RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*


COPY --from=builder /opt/venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"


RUN useradd -m bithumb_scanner && \
    mkdir -p /app/data && \
    chown bithumb_scanner:bithumb_scanner /app/data

WORKDIR /app
USER bithumb_scanner

COPY --chown=bithumb_scanner:bithumb_scanner . .

ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app \
    STATE_PATH=/app/data/state.json

HEALTHCHECK --interval=30s --timeout=10s \
    CMD python -c "import requests; requests.get('http://localhost:8000', timeout=5)" || exit 1


CMD ["python3", "main.py"]