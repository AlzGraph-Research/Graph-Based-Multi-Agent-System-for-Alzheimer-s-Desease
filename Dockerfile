# AlzGraph web app + the cluster orchestrator + the free LLM gateway, on a Hugging Face
# Space that joins your tailnet with Tailscale in userspace-networking mode (no root, no
# TUN device: a Space has neither). Build context: the repository root.

# --- stage 1: the React frontend ----------------------------------------------------------
FROM node:24-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN npm ci
COPY web/ ./
RUN npm run build

# --- stage 2: Tailscale (official installer: the current stable release) ------------------
FROM debian:bookworm-slim AS tailscale
RUN apt-get update && apt-get install -y --no-install-recommends curl ca-certificates \
    && curl -fsSL https://tailscale.com/install.sh | sh \
    && mkdir /ts && cp "$(command -v tailscale)" "$(command -v tailscaled)" /ts/

# --- stage 3: the app ---------------------------------------------------------------------
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN useradd --create-home --uid 1000 user
WORKDIR /app

# Node (for the Claude Code and Gemini CLIs, which need Node 20+)
COPY --from=web /usr/local/bin/node /usr/local/bin/node
COPY --from=web /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && npm install -g @anthropic-ai/claude-code @google/gemini-cli && npm cache clean --force

COPY --from=tailscale /ts/tailscale /ts/tailscaled /usr/local/bin/

COPY pyproject.toml ./
RUN mkdir -p src/alzgraph && touch src/alzgraph/__init__.py \
    && pip install ".[api]" google-genai && pip uninstall -y alzgraph && rm -rf src build
COPY src/ ./src/
RUN pip install --no-deps . && rm -rf build
COPY --from=web /web/dist /app/static
COPY deploy/hf-space-cluster/start.sh /app/start.sh

ENV HOME=/home/user \
    ALZGRAPH_STATIC_DIR=/app/static \
    ALZGRAPH_DATA_ROOT=/home/user/data \
    ALZGRAPH_APP_CACHE=/home/user/.cache/alzgraph \
    ALZGRAPH_CLUSTER=cloud \
    CLUSTER_HOST=127.0.0.1 CLUSTER_PORT=8700 \
    PORT=7860

USER user
WORKDIR /home/user
EXPOSE 7860
CMD ["sh", "/app/start.sh"]
