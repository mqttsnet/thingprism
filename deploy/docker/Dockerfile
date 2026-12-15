# syntax=docker/dockerfile:1.7
# Build context: repository root.  docker build -f deploy/docker/Dockerfile .
#
# Stages
#   web           build the Vue SPA and the phone app (at /m/) once, on the build host's platform
#   browser       Python 3.13 + Chromium and its system libraries, for the runner (publishing)
#   python-base   browser + uv
#   server-dev    toolchain image for deploy/compose/compose.dev.yaml (source is bind-mounted)
#   server-build  install the server into /opt/venv (no dev deps, not editable)
#   runtime       final image: non-root, data in /data, serves API + SPA on :8736

ARG PYTHON_IMAGE=python:3.13-slim-bookworm
ARG NODE_IMAGE=node:24-bookworm-slim
ARG UV_VERSION=0.13.13
# Must match the playwright version in server/uv.lock (tests/test_cli.py checks it).
ARG PLAYWRIGHT_VERSION=1.65.3

FROM --platform=$BUILDPLATFORM ${NODE_IMAGE} AS web
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0
WORKDIR /src
RUN corepack enable
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web/package.json apps/web/
COPY apps/phone/package.json apps/phone/
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm install --frozen-lockfile --filter '@thingprism/phone...'
COPY apps/web apps/web
COPY apps/phone apps/phone
# The web app first, then the phone app into its dist/m/ (the phone app depends on the web app).
RUN pnpm --filter '@thingprism/phone...' build

FROM ${PYTHON_IMAGE} AS browser
ARG PLAYWRIGHT_VERSION
ENV PLAYWRIGHT_BROWSERS_PATH=/opt/ms-playwright
# Playwright's installer knows which Debian packages Chromium needs. It is removed again: the
# server's own environment brings the same Playwright version. Its Node driver needs libatomic.
# apt retries a failed download (the Debian CDN answers 502 now and then); the installer's own apt
# calls read the same setting.
RUN printf 'Acquire::Retries "5";\n' > /etc/apt/apt.conf.d/80-retries \
 && apt-get update \
 && apt-get install --yes --no-install-recommends libatomic1 \
 && pip install --no-cache-dir --root-user-action=ignore "playwright==${PLAYWRIGHT_VERSION}" \
 && playwright install --with-deps --no-shell chromium \
 && pip uninstall --yes --root-user-action=ignore playwright pyee greenlet typing-extensions \
 && rm -rf /var/lib/apt/lists/* /root/.cache \
 && chmod -R a+rX /opt/ms-playwright

FROM browser AS python-base
ARG UV_VERSION
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv
RUN pip install --no-cache-dir --root-user-action=ignore "uv==${UV_VERSION}"

FROM python-base AS server-dev
ENV PATH=/opt/venv/bin:$PATH
WORKDIR /workspace/server

FROM python-base AS server-build
ENV UV_COMPILE_BYTECODE=1
WORKDIR /src/server
COPY server/pyproject.toml server/uv.lock server/README.md ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project
COPY server/src src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

FROM browser AS runtime
ARG VERSION=0.0.0
ARG COMMIT=unknown
# How the update dialog tells the deployer to update: `docker` (pull the published image) or
# `source` (`make image` passes it: rebuild from the checkout with scripts/update-source.sh).
ARG DEPLOYMENT=docker
LABEL org.opencontainers.image.title="ThingPrism" \
      org.opencontainers.image.description="Self-hosted AI content operations workbench" \
      org.opencontainers.image.source="https://github.com/mqttsnet/thingprism" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${COMMIT}"
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH=/opt/venv/bin:$PATH \
    THINGPRISM_DATA_DIR=/data \
    THINGPRISM_HOST=0.0.0.0 \
    THINGPRISM_PORT=8736 \
    THINGPRISM_WEB_DIST=/opt/thingprism/web \
    THINGPRISM_DEPLOYMENT=${DEPLOYMENT} \
    THINGPRISM_COMMIT=${COMMIT}
RUN groupadd --system --gid 10001 thingprism \
 && useradd --system --uid 10001 --gid thingprism --home-dir /data --shell /usr/sbin/nologin thingprism \
 && mkdir -p /data && chown thingprism:thingprism /data && chmod 700 /data
COPY --from=server-build /opt/venv /opt/venv
COPY --from=web /src/apps/web/dist /opt/thingprism/web
USER thingprism:thingprism
VOLUME ["/data"]
EXPOSE 8736
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD ["python", "-c", "import sys, urllib.request; sys.exit(urllib.request.urlopen('http://127.0.0.1:8736/api/health', timeout=4).status != 200)"]
CMD ["thingprism", "all"]
