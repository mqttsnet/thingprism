# The program for a computer without a screen: the server's own code frozen into one folder, without the
# web UI. Built on glibc 2.28, so that it also starts on Debian 10, Ubuntu 20.04, RHEL 8 and later.
#
#   docker build -f deploy/headless/Dockerfile --target files --output dist/headless .
FROM ghcr.io/astral-sh/uv:0.13.13 AS uv

FROM almalinux:8 AS build
# PyInstaller reads and changes the libraries with binutils.
RUN dnf install -y binutils && dnf clean all
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PYTHON=3.13 UV_PYTHON_PREFERENCE=only-managed UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/venv UV_HTTP_RETRIES=10
WORKDIR /src
COPY VERSION ./
COPY server/pyproject.toml server/uv.lock server/README.md ./server/
RUN uv sync --project server --frozen --no-dev --group desktop --no-install-project
COPY server/ ./server/
COPY apps/desktop/sidecar/ ./apps/desktop/sidecar/
RUN uv sync --project server --frozen --no-dev --group desktop --no-editable
ENV THINGPRISM_SIDECAR_NAME=thingprism
RUN /venv/bin/pyinstaller --noconfirm --clean --log-level WARN --distpath /dist --workpath /tmp/work \
    apps/desktop/sidecar/thingprism-server.spec
RUN /dist/thingprism/thingprism --version && /dist/thingprism/thingprism --check-bundle
RUN mkdir /out && tar -C /dist -czf /out/headless.tar.gz --owner=0 --group=0 thingprism

FROM scratch AS files
COPY --from=build /out/ /
