ARG PYTHON_BASE=python:3.14-slim
FROM ${PYTHON_BASE} AS base
FROM base AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.21 /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_PYTHON_DOWNLOADS=0 UV_COMPILE_BYTECODE=1
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

FROM base
WORKDIR /app
RUN useradd --system --user-group --no-create-home appuser
COPY --from=build /app/.venv /app/.venv
ENV PATH="/app/.venv/bin:${PATH}"
COPY --chown=appuser:appuser app/ app/
COPY --chown=appuser:appuser migrations/ migrations/
COPY --chown=appuser:appuser alembic.ini .
USER appuser
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--workers", "1", "--no-access-log"]
