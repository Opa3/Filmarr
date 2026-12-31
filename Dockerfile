# One image: FastAPI backend and the built web UI.
#
# Targets:
#   check    lint, type check and tests for backend and frontend, example compose, changelog
#            snippets (used by CI, produces no image)
#   runtime  the application image (default)

# Registry for the official base images. Override to use a mirror, for example
#   --build-arg BASE_REGISTRY=public.ecr.aws/docker/library
ARG BASE_REGISTRY=docker.io/library
ARG PYTHON_VERSION=3.13
ARG NODE_VERSION=22
ARG UV_VERSION=0.11.32
ARG DOCKER_CLI_VERSION=29

# ---------------------------------------------------------------------------- frontend
FROM ${BASE_REGISTRY}/node:${NODE_VERSION}-bookworm-slim AS frontend-deps
ENV CI=true \
    PNPM_HOME=/pnpm \
    COREPACK_ENABLE_DOWNLOAD_PROMPT=0
RUN corepack enable
WORKDIR /app/frontend
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
RUN --mount=type=cache,id=filmarr-pnpm,target=/pnpm/store \
    pnpm install --frozen-lockfile
COPY frontend/ ./
# The setup assistant hands out the skill for Hermes (frontend/src/lib/setup/skill.ts).
COPY docs/hermes/SKILL.md /app/docs/hermes/SKILL.md

FROM frontend-deps AS frontend-check
# Filmarr's Tdarr plugin is JavaScript and lives with the backend; Node tests it.
COPY backend/src/filmarr/integrations/transcoder/tdarr_plugin.js /app/backend/src/filmarr/integrations/transcoder/
COPY backend/tests/integrations/transcoder/tdarr_plugin.test.js /app/backend/tests/integrations/transcoder/
RUN pnpm lint && pnpm check && pnpm test \
    && node --test /app/backend/tests/integrations/transcoder/tdarr_plugin.test.js \
    && touch /frontend-ok

FROM frontend-deps AS frontend-build
RUN pnpm build

# ----------------------------------------------------------------------------- backend
FROM ${BASE_REGISTRY}/python:${PYTHON_VERSION}-slim-bookworm AS backend-base
ARG UV_VERSION
RUN pip install --no-cache-dir --disable-pip-version-check "uv==${UV_VERSION}"
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=0 \
    UV_PROJECT_ENVIRONMENT=/opt/venv
WORKDIR /app/backend

FROM backend-base AS backend-check
RUN --mount=type=cache,id=filmarr-uv,target=/root/.cache/uv \
    --mount=type=bind,source=backend/pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=backend/uv.lock,target=uv.lock \
    uv sync --locked --no-install-project
COPY backend/ ./
RUN --mount=type=cache,id=filmarr-uv,target=/root/.cache/uv \
    uv sync --locked
RUN uv run --no-sync ruff format --check . \
    && uv run --no-sync ruff check . \
    && uv run --no-sync mypy \
    && uv run --no-sync pytest \
    && touch /backend-ok

FROM backend-base AS backend-build
RUN --mount=type=cache,id=filmarr-uv,target=/root/.cache/uv \
    --mount=type=bind,source=backend/pyproject.toml,target=pyproject.toml \
    --mount=type=bind,source=backend/uv.lock,target=uv.lock \
    uv sync --locked --no-dev --no-install-project
COPY backend/ ./
# The built UI ships inside the Python package and is served by the backend.
COPY --from=frontend-build /app/frontend/build ./src/filmarr/static
RUN --mount=type=cache,id=filmarr-uv,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable

# ------------------------------------------------------------------------ compose files
# The example compose must stay valid (docs/installation.md). Only the file is read, no daemon
# is needed.
FROM ${BASE_REGISTRY}/docker:${DOCKER_CLI_VERSION}-cli AS compose-check
WORKDIR /compose
COPY docker/compose.example.yaml docker/env.example ./
RUN docker compose --file compose.example.yaml --env-file env.example config --quiet \
    && touch /compose-ok

# --------------------------------------------------------------------------- changelog
# Every pull request adds a snippet to changelog.d/ (changelog.d/README.md). They must be
# well-formed, and the tool that merges them at a release must work.
FROM ${BASE_REGISTRY}/python:${PYTHON_VERSION}-slim-bookworm AS changelog-check
WORKDIR /repo
COPY CHANGELOG.md ./
COPY changelog.d/ changelog.d/
COPY scripts/changelog.py scripts/test_changelog.py scripts/
RUN python -m unittest discover --start-directory scripts --pattern 'test_*.py' \
    && python scripts/changelog.py check \
    && touch /changelog-ok

# ------------------------------------------------------------------------------- check
FROM scratch AS check
COPY --from=backend-check /backend-ok /backend-ok
COPY --from=frontend-check /frontend-ok /frontend-ok
COPY --from=compose-check /compose-ok /compose-ok
COPY --from=changelog-check /changelog-ok /changelog-ok

# ----------------------------------------------------------------------------- runtime
FROM ${BASE_REGISTRY}/python:${PYTHON_VERSION}-slim-bookworm AS runtime
COPY --from=backend-build /opt/venv /opt/venv
COPY docker/entrypoint.sh /usr/local/bin/entrypoint.sh

ENV PATH="/opt/venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    FILMARR_CONFIG_DIR=/config \
    FILMARR_PORT=8586 \
    PUID=1000 \
    PGID=1000

VOLUME ["/config"]
EXPOSE 8586
# Checked every 2 s while starting, so the container counts as healthy as soon as it answers.
HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --start-interval=2s --retries=3 \
    CMD ["python", "-m", "filmarr.healthcheck"]

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["filmarr"]
