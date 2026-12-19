FROM python:3.12-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
COPY pyproject.toml ./
COPY trajectory ./trajectory
RUN pip install -e ".[semantic]" && playwright install --with-deps chromium
COPY alembic.ini ./
COPY migrations ./migrations
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn trajectory.api.app:app --host 0.0.0.0 --port 8000"]
