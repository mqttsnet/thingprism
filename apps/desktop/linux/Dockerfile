# syntax=docker/dockerfile:1.7
# Linux desktop packages (.deb, .rpm) built in Docker, and an image that tests them under Xvfb.
# Build context: repository root. `make desktop-linux` runs both.
#
#   docker build -f apps/desktop/linux/Dockerfile --target packages --output type=local,dest=apps/desktop/dist/linux .
#   docker build -f apps/desktop/linux/Dockerfile --target verify -t thingprism-desktop-verify .
#
# Stages
#   web       build the Vue SPA
#   sidecar   freeze server + SPA with PyInstaller (the official Python image has a shared libpython)
#   desktop   build the Tauri shell and bundle .deb / .rpm for the build platform's architecture
#   packages  only the packages, for --output
#   driver    tauri-driver, the WebDriver server for Tauri apps
#   verify    Debian with the .deb installed; runs scripts/smoke.mjs under Xvfb, and with
#             `node /opt/webview.mjs` the WebView test (scripts/webview.mjs) through WebKitWebDriver

ARG PYTHON_IMAGE=python:3.13-slim-bookworm
ARG NODE_IMAGE=node:24-bookworm-slim
ARG RUST_IMAGE=rust:1-bookworm
ARG UV_VERSION=0.13.13
# Keep equal to TAURI_DRIVER_VERSION in .github/workflows/desktop.yml.
ARG TAURI_DRIVER_VERSION=2.2.0

FROM ${NODE_IMAGE} AS node

FROM node AS web
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0
WORKDIR /src
RUN corepack enable
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web/package.json apps/web/
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm install --frozen-lockfile --filter @thingprism/web
COPY apps/web apps/web
RUN pnpm --filter @thingprism/web build

FROM ${PYTHON_IMAGE} AS sidecar
ARG UV_VERSION
RUN apt-get update && apt-get install -y --no-install-recommends binutils \
    && rm -rf /var/lib/apt/lists/* \
    && pip install --no-cache-dir --root-user-action=ignore "uv==${UV_VERSION}"
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_HTTP_RETRIES=10 UV_PROJECT_ENVIRONMENT=/opt/sidecar
WORKDIR /src
COPY server/pyproject.toml server/uv.lock server/README.md server/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --project server --frozen --no-dev --group desktop --no-install-project
COPY server/src server/src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --project server --frozen --no-dev --group desktop --no-editable
COPY apps/desktop/sidecar apps/desktop/sidecar
COPY --from=web /src/apps/web/dist apps/web/dist
RUN THINGPRISM_SIDECAR_WEB_DIST=/src/apps/web/dist /opt/sidecar/bin/pyinstaller --noconfirm --log-level WARN \
        --distpath /out --workpath /tmp/pyinstaller apps/desktop/sidecar/thingprism-server.spec \
    && /out/thingprism-server/thingprism-server --version && /out/thingprism-server/thingprism-server --check-bundle

FROM ${RUST_IMAGE} AS desktop
RUN apt-get update && apt-get install -y --no-install-recommends \
        libwebkit2gtk-4.1-dev libxdo-dev libssl-dev libayatana-appindicator3-dev librsvg2-dev file \
    && rm -rf /var/lib/apt/lists/*
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules /usr/local/lib/node_modules
RUN ln -s /usr/local/lib/node_modules/corepack/dist/corepack.js /usr/local/bin/corepack && corepack enable
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0 CARGO_TERM_COLOR=never
WORKDIR /src
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/desktop/package.json apps/desktop/
RUN --mount=type=cache,id=pnpm-store,target=/root/.local/share/pnpm/store \
    pnpm install --frozen-lockfile --filter @thingprism/desktop
# Only what the build reads, so that editing the test scripts does not rebuild the packages.
COPY apps/desktop/splash apps/desktop/splash
COPY apps/desktop/linux/com.mqttsnet.thingprism.policy apps/desktop/linux/
COPY apps/desktop/src-tauri apps/desktop/src-tauri
COPY --from=sidecar /out/thingprism-server apps/desktop/src-tauri/binaries/server
WORKDIR /src/apps/desktop
RUN --mount=type=cache,id=cargo-registry,target=/usr/local/cargo/registry \
    --mount=type=cache,id=thingprism-desktop-target,target=/src/apps/desktop/src-tauri/target \
    rm -rf src-tauri/target/release/bundle \
    && pnpm exec tauri build --ci --bundles deb,rpm \
    && mkdir -p /out \
    && cp src-tauri/target/release/bundle/deb/*.deb src-tauri/target/release/bundle/rpm/*.rpm /out/ \
    && cp src-tauri/Cargo.lock /out/

FROM scratch AS packages
COPY --from=desktop /out/ /

FROM ${RUST_IMAGE} AS driver
ARG TAURI_DRIVER_VERSION
RUN --mount=type=cache,id=cargo-registry,target=/usr/local/cargo/registry \
    cargo install tauri-driver --locked --version "${TAURI_DRIVER_VERSION}" --root /opt/tauri-driver

FROM debian:bookworm-slim AS verify
# This stage downloads a few hundred packages; retry the odd mirror error instead of failing the build.
RUN --mount=type=bind,from=desktop,source=/out,target=/packages \
    apt-get update \
    && apt-get install -y --no-install-recommends -o Acquire::Retries=5 /packages/*.deb \
        xvfb xauth dbus dbus-x11 imagemagick nodejs procps fonts-noto-cjk webkit2gtk-driver \
    && rm -rf /var/lib/apt/lists/*
COPY --from=driver /opt/tauri-driver/bin/tauri-driver /usr/local/bin/tauri-driver
COPY apps/desktop/scripts/smoke.mjs apps/desktop/scripts/webview.mjs /opt/
ENV WEBKIT_DISABLE_DMABUF_RENDERER=1 LIBGL_ALWAYS_SOFTWARE=1 NO_AT_BRIDGE=1
CMD ["sh", "-c", "dbus-run-session -- xvfb-run -a -s '-screen 0 1280x860x24' node /opt/smoke.mjs \"$(command -v thingprism-desktop)\" --screenshot /out/linux-desktop.png"]
