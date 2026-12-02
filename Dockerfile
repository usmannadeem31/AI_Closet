# syntax=docker/dockerfile:1
# UI/tests can run without CUDA; the final target adds local GPU inference.
FROM python:3.12-slim-bookworm AS ui
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app:/app/web:/app/scripts \
    AI_CLOSET_HOST=0.0.0.0 \
    HF_HOME=/home/closet/.cache/huggingface \
    AI_CLOSET_TRYON_CACHE=/home/closet/.cache/ai-closet \
    AI_CLOSET_TRYON_PYTHON=/home/closet/venvs/ai-closet-tryon/bin/python
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates git libgomp1 libnuma1 && rm -rf /var/lib/apt/lists/*
COPY requirements-web.txt ./
RUN python -m pip install --no-cache-dir -r requirements-web.txt
RUN groupadd --gid 1000 closet && useradd --uid 1000 --gid closet --create-home closet
COPY requirements*.txt ./
COPY web/ ./web/
COPY scripts/ ./scripts/
COPY agents/ ./agents/
COPY data/images/sample-white-tshirt.jpg ./data/images/sample-white-tshirt.jpg
RUN mkdir -p /app/data /app/logs \
    /home/closet/.cache /home/closet/venvs && \
    chown -R closet:closet /app/data /app/logs /home/closet
USER closet
EXPOSE 7860
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:7860/',timeout=3).close()"
# One worker is intentional: the GPU gate and model ownership live in this process.
CMD ["python", "web/app.py"]

FROM ui AS test
USER root
RUN python -m pip install --no-cache-dir -r requirements-dev.txt
USER closet
CMD ["python", "scripts/run_tests.py"]

FROM ui AS gpu
USER root
RUN python -m pip install --no-cache-dir -r requirements.txt && python -m pip check
# Triton compiles its GPU driver helper when the model first starts.
RUN apt-get update && apt-get install -y --no-install-recommends build-essential \
    && rm -rf /var/lib/apt/lists/*
USER closet
