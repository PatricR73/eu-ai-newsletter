FROM python:3.11-slim

WORKDIR /app

COPY sidecar/requirements.txt .
RUN pip install --no-cache-dir --default-timeout=120 --retries=10 \
    --extra-index-url https://download.pytorch.org/whl/cpu \
    -r requirements.txt

COPY sidecar/main.py sidecar/test_main.py ./
COPY scripts/llm_judge.py scripts/relevance_scorer.py scripts/summarizer.py scripts/_llm_common.py ./
COPY config ./config

ENV CONFIG_DIR=/app/config

CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]
