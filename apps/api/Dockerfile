# Built from the repo root (docker-compose.yml's build.context: .) so the
# uv workspace (packages/domain + apps/api) resolves as it does locally.
FROM python:3.12-slim AS base

RUN pip install --no-cache-dir uv

WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY packages/domain/pyproject.toml packages/domain/pyproject.toml
COPY apps/api/pyproject.toml apps/api/pyproject.toml
RUN uv sync --frozen --no-dev --no-install-workspace --package synapse-api --package synapse-domain

COPY packages/domain packages/domain
COPY apps/api apps/api
RUN uv sync --frozen --no-dev --package synapse-api --package synapse-domain

WORKDIR /app/apps/api
# Shell form (not exec-form ENTRYPOINT) so $PORT expands: docker-compose
# doesn't set it (falls back to 8000), hosts like Render inject their own
# at deploy time and require the process to bind to it.
CMD exec uv run --no-sync --project /app python -m uvicorn synapse_api.main:app --host 0.0.0.0 --port ${PORT:-8000}
