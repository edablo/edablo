# T2342 (epic T719): the edablo panel as one image -- FastAPI backend + built frontend.
# It is the SELF-HOSTED image: EDABLO_MODE=single is baked in.
#
#   docker build --build-arg COMMIT_SHA=$(git rev-parse HEAD) -t edablo:$(cat VERSION) .
#
# The release build lives in .github/workflows/release-image.yml.

# ── 1. frontend ──────────────────────────────────────────────────────────────
FROM node:20.20.1-bookworm-slim AS frontend
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ARG COMMIT_SHA=""
# Empty = no browser telemetry.
ENV VITE_SENTRY_DSN="" COMMIT_SHA=${COMMIT_SHA}
RUN NODE_OPTIONS=--max-old-space-size=4096 npm run build \
 && node scripts/third_party_npm.cjs dist/THIRD_PARTY_NPM.txt

# ── 2. python packages ───────────────────────────────────────────────────────
FROM python:3.13.18-slim-trixie AS wheels
RUN apt-get update \
 && apt-get install -y --no-install-recommends g++ pkg-config libicu-dev \
 && rm -rf /var/lib/apt/lists/*
COPY requirements.lock /tmp/requirements.lock
COPY mcp/requirements.lock /tmp/mcp-requirements.lock
COPY selfhosted/requirements-pyicu.lock /tmp/requirements-pyicu.lock
# --require-hashes: a package that was replaced on the index stops the build (T2496).
# --only-binary: nothing is built from source, because pip fetches build tools unchecked.
# mcp-requirements: the MCP server for AI assistants (mcp/server.py, `edablo mcp`).
RUN pip install --no-cache-dir --require-hashes --only-binary=:all: --prefix=/install \
      -r /tmp/requirements.lock -r /tmp/mcp-requirements.lock
# PyICU is not in the lock (our hosts take it from apt); without it names sort by code
# point, i.e. "Ł" after "Z" (backend/collation.py). It exists as source only: its build
# tool comes from the same lock, and --no-build-isolation keeps pip from fetching another.
RUN cd /tmp \
 && awk '/^setuptools==/,!/\\$/' requirements-pyicu.lock > build.lock \
 && awk '/^pyicu==/,!/\\$/' requirements-pyicu.lock > pyicu.lock \
 && pip install --no-cache-dir --require-hashes --only-binary=:all: -r build.lock \
 && pip install --no-cache-dir --require-hashes --no-build-isolation --prefix=/install -r pyicu.lock

# ── 3. the image ─────────────────────────────────────────────────────────────
FROM python:3.13.18-slim-trixie
LABEL org.opencontainers.image.title="edablo" \
      org.opencontainers.image.licenses="AGPL-3.0-or-later" \
      org.opencontainers.image.source="https://github.com/edablo/edablo"
# poppler-utils: PDF thumbnails (pdftoppm). libicu76: PyICU. postgresql-client-17:
# pg_dump of the bundled Postgres before a switch to many companies (T2361).
RUN apt-get update \
 && apt-get install -y --no-install-recommends poppler-utils libicu76 postgresql-client-17 \
 && rm -rf /var/lib/apt/lists/* \
 && useradd --uid 1000 --create-home edablo \
 && install -d -o edablo -g edablo /data /cad /cad/cache /cad/queue /cad/work
COPY --from=wheels /install /usr/local

WORKDIR /app
COPY VERSION LICENSE NOTICE TRADEMARKS.md THIRD_PARTY_NOTICES.md CHANGELOG.md auth.py config.py ./
COPY licenses ./licenses
# The install files travel inside the image: a customer needs nothing but the image
# (selfhosted/README.md, "Get the installation files").
COPY selfhosted ./selfhosted
COPY app_templates ./app_templates
COPY templates ./templates
COPY backend ./backend
COPY mcp ./mcp
# The Help button and /api/docs answer from the user manual (backend/manual.py).
COPY docs/manual/en ./docs/manual/en
COPY --from=frontend /src/frontend/dist ./frontend/dist
COPY selfhosted/entrypoint.sh /usr/local/bin/edablo
RUN chmod 0755 /usr/local/bin/edablo
RUN python -m compileall -q backend auth.py config.py

ARG COMMIT_SHA=""
# Everything the panel writes goes to /data (one volume); the code in /app is owned by
# root and stays read-only to the process. Every variable below replaces a default in the
# code that names one of OUR machines -- test_selfhosted_package.py keeps the list complete.
ENV EDABLO_MODE=single \
    EDABLO_SELF_HOSTED=1 \
    EDABLO_COMMIT=${COMMIT_SHA} \
    PANEL_ENV=live \
    PANEL_DIR=/app \
    PANEL_EDIT_DIR=/app \
    PANEL_DATA_DIR=/data/tenants \
    SESSION_FILE=/data/state/sessions.json \
    THUMB_CACHE_DIR=/data/cache/thumbnails \
    EDABLO_STATE_DIR=/data/state \
    EDABLO_USAGE_STATE=/data/state/usage_collector.json \
    EDABLO_MAINTENANCE_FILE=/data/state/maintenance.json \
    EDABLO_GEO_CACHE_ROOT=/data/cache \
    EDABLO_CAD_DIR=/cad \
    USAGE_ALERT_WEBHOOK_URL="" \
    N8N_WEBHOOK_HOSTS="" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    MALLOC_ARENA_MAX=2

USER edablo
VOLUME /data
EXPOSE 8080
# start-period covers a first start, where Baserow migrates an empty database.
HEALTHCHECK --interval=30s --timeout=10s --retries=3 --start-period=15m \
  CMD ["edablo", "healthcheck"]
ENTRYPOINT ["edablo"]
CMD ["serve"]
