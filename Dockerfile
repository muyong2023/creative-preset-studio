# Studio app image: builds the React UI and serves it from the FastAPI backend.
FROM node:22-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /srv/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --extra s3 --no-install-project
COPY backend/app ./app
COPY presets /srv/presets
COPY workflows /srv/workflows
COPY --from=ui /ui/dist /srv/frontend/dist

ENV PRESETS_DIR=/srv/presets \
    WORKFLOWS_DIR=/srv/workflows \
    FRONTEND_DIST=/srv/frontend/dist \
    LOCAL_OUTPUT_DIR=/data/outputs \
    PATH="/srv/backend/.venv/bin:$PATH"

EXPOSE 8000
CMD ["uvicorn", "--factory", "app.main:create_app", "--host", "0.0.0.0", "--port", "8000"]
