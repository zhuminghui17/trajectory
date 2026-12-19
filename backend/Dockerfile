FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 \
    TRAJECTORY_DATA_DIR=/app/data \
    HF_HOME=/app/data/hf-cache \
    PORT=8000

# CPU-only PyTorch for the embedding model: the default wheel bundles CUDA and adds several GB.
RUN pip install torch --index-url https://download.pytorch.org/whl/cpu

# Playwright's bundled Node driver needs libatomic, which python:slim does not ship.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml ./
COPY trajectory ./trajectory
RUN pip install -e ".[semantic]" && playwright install --with-deps chromium
COPY alembic.ini ./
COPY migrations ./migrations

# /app/data holds screenshots and the model cache: mount a persistent volume there.
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn trajectory.api.app:app --host 0.0.0.0 --port ${PORT} --proxy-headers --forwarded-allow-ips='*'"]
