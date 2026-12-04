# Web platform image (Hugging Face Space, sdk: docker, app_port: 7860).

# --- stage 1: build the React frontend -------------------------------------------------
FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# --- stage 2: Python API serving the built frontend ------------------------------------
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

# Hugging Face runs Spaces as uid 1000.
RUN useradd --create-home --uid 1000 user
WORKDIR /app

COPY pyproject.toml ./
COPY src/ ./src/
RUN pip install ".[api]"

COPY --from=web /web/dist /app/static

ENV HOME=/home/user \
    ALZGRAPH_STATIC_DIR=/app/static \
    ALZGRAPH_DATA_ROOT=/home/user/data \
    ALZGRAPH_APP_CACHE=/home/user/.cache/alzgraph \
    PORT=7860

USER user
WORKDIR /home/user
EXPOSE 7860
CMD ["python", "-m", "alzgraph.api"]
