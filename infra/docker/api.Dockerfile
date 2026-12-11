# The API image. It also serves the built web app at / (one origin, no Node server in production).
# Build from the repo root: docker build -f infra/docker/api.Dockerfile -t careeros-api .
# Base images are pinned by digest (multi-arch, so the same line builds on the ARM VM and in CI).

FROM node:24.23.0-trixie-slim@sha256:83079001d4ca6bf276035aa1c7b819b9542fc87a858a4fdc52ccc014bbf92143 AS web
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0
WORKDIR /src
COPY . .
# corepack installs the pnpm version named in package.json "packageManager".
RUN corepack enable \
 && pnpm install --frozen-lockfile --filter "@careeros/web..." \
 && pnpm --dir apps/web build

FROM python:3.14.11-slim-trixie@sha256:4f5e968fa5626f4e8cd05b669f930d985d25643c98017d71e4a013f42c5debe0 AS api
COPY --from=ghcr.io/astral-sh/uv:0.12.19@sha256:04d046b13e60d6bcec73cbc5e1cad25d680dea90c8573340950a0ac2d1aef424 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
# The code finds rules/ next to src/ (Path(__file__).parents[3]), so the package stays an editable
# install in /app with rules/, and migrations/ + alembic.ini for the migrate service.
COPY apps/api/src ./src
COPY apps/api/rules ./rules
COPY apps/api/migrations ./migrations
COPY apps/api/alembic.ini ./
# The job-vector model (about 64 MB) is fetched here, pinned and checked by SHA-256, so the
# running containers never download anything (platform/embed.py).
RUN uv sync --frozen --no-dev \
 && HF_HUB_DISABLE_TELEMETRY=1 /app/.venv/bin/python -m careeros_api.worker_main fetch-model

FROM python:3.14.11-slim-trixie@sha256:4f5e968fa5626f4e8cd05b669f930d985d25643c98017d71e4a013f42c5debe0
RUN useradd --system --uid 10001 --no-create-home --shell /usr/sbin/nologin careeros
COPY --from=api /app /app
COPY --from=web /src/apps/web/build/client /app/web
# No .pyc writes at run time, so the container can run with a read-only file system.
ENV PATH="/app/.venv/bin:$PATH" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 CAREEROS_WEB_DIR=/app/web
WORKDIR /app
USER 10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=3)"]
# No --forwarded-allow-ips "*": uvicorn would then believe the left-most X-Forwarded-For entry, which the
# caller writes. The API reads the client address itself, trusting only CAREEROS_TRUSTED_PROXIES.
CMD ["uvicorn", "careeros_api.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers"]
