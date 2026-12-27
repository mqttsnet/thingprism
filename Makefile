# ThingPrism developer commands. Run `make help`.
#
# Backend commands use a local `uv` when installed, otherwise the dev container
# (deploy/compose/compose.dev.yaml). Frontend commands use a local pnpm (Node 22/24
# with corepack), otherwise the node container.

SHELL := /bin/bash
.DEFAULT_GOAL := help

DEV      := docker compose -f deploy/compose/compose.dev.yaml
VERSION  := $(shell cat VERSION)
COMMIT   := $(shell git rev-parse --short HEAD 2>/dev/null || echo unknown)
IMAGE    ?= thingprism:local
FROM     ?= mqttsnet/thingprism:0.0.1
E2E_MODES ?= personal team
MODE     ?= personal
PG_LOCAL := postgresql+psycopg://thingprism:thingprism@127.0.0.1:55432/thingprism
PG_DEV   := postgresql+psycopg://thingprism:thingprism@postgres:5432/thingprism

ifneq ($(shell command -v uv 2>/dev/null),)
PY     := cd server && uv run
PY_PG  := cd server && THINGPRISM_TEST_DATABASE_URL=$(PG_LOCAL) uv run
else
PY     := $(DEV) run --rm --no-deps -T -e UV_FROZEN=1 api uv run
PY_PG  := $(DEV) run --rm --no-deps -T -e UV_FROZEN=1 -e THINGPRISM_TEST_DATABASE_URL=$(PG_DEV) api uv run
endif

ifneq ($(shell command -v pnpm 2>/dev/null),)
PNPM := COREPACK_ENABLE_DOWNLOAD_PROMPT=0 pnpm
else
PNPM := $(DEV) run --rm --no-deps -T web corepack pnpm
endif

.PHONY: help dev down install check check-server check-web check-contracts fmt test-pg openapi lock image update up smoke upgrade upgrade-release release-migrations e2e desktop-linux version-sync screenshots

help: ## Show this help
	@grep -hE '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

dev: ## Start api (hot reload) + web (Vite) at http://127.0.0.1:5173
	$(DEV) up --build

dev-mock: ## Like dev, but accounts log in and publish to stand-in platform sites (tools/mock-platforms)
	$(DEV) -f deploy/compose/compose.dev.mock.yaml up --build

down: ## Stop the dev stack (keeps volumes)
	$(DEV) -f deploy/compose/compose.dev.mock.yaml --profile pg down

install: ## Install web dependencies
	$(PNPM) install --frozen-lockfile

check: check-server check-web check-contracts ## Everything CI runs, except the image build
	node scripts/sync-version.mjs --check

check-server: ## Backend: format, lint, types, tests (SQLite)
	$(PY) ruff format --check .
	$(PY) ruff check .
	$(PY) pyright
	$(PY) pytest

check-web: install ## Frontend: lint, types, unit tests
	$(PNPM) lint
	$(PNPM) typecheck
	$(PNPM) test

check-contracts: openapi ## Fail if the OpenAPI snapshot or generated types are stale
	git diff --exit-code -- contracts apps/web/src/shared/api/generated

fmt: ## Auto-format backend and frontend
	$(PY) ruff format .
	$(PY) ruff check --fix .
	$(PNPM) exec eslint . --fix

test-pg: ## Backend tests against PostgreSQL (container)
	$(DEV) --profile pg up -d --wait postgres
	$(PY_PG) pytest

openapi: ## Regenerate contracts/ (the API and every code) and the web API types
	$(PY) thingprism openapi --output ../contracts/openapi.json --reasons ../contracts/reasons.json
	$(PNPM) gen:api

lock: ## Re-resolve backend dependencies (server/uv.lock)
	$(DEV) run --rm --no-deps -T api uv lock

image: ## Build the runtime image ($(IMAGE))
	docker build -f deploy/docker/Dockerfile --build-arg VERSION=$(VERSION) --build-arg COMMIT=$(COMMIT) --build-arg DEPLOYMENT=source -t $(IMAGE) .

update: ## Update this checkout to the newest release, rebuild and restart (TAG=v0.0.6 for another)
	./scripts/update-source.sh $(TAG)

up: ## Run the built image in personal mode (deploy/compose/compose.yaml)
	THINGPRISM_IMAGE=$(IMAGE) docker compose -f deploy/compose/compose.yaml up -d
	@echo "http://127.0.0.1:8736 — setup token: docker compose -f deploy/compose/compose.yaml exec thingprism cat /data/setup-token"

smoke: ## Start the built image on a throwaway volume and probe health + SPA
	./scripts/smoke.sh $(IMAGE)

upgrade: ## Upgrade rehearsal: data from FROM (an older image) must survive $(IMAGE); MODE=personal|team
	./scripts/upgrade.sh $(FROM) $(IMAGE) $(MODE)

upgrade-release: ## The release gate: upgrade from :latest (SQLite + PostgreSQL) and scripts/upgrade-from.txt
	./scripts/upgrade-release.sh $(IMAGE)

release-migrations: ## Before a release: record its new migrations in released.txt (then never edit them)
	$(PY) python ../scripts/released_migrations.py --add

e2e: ## Browser tests on the built image: personal (SQLite) and team (PostgreSQL), incl. container rebuild
	./e2e/run.sh $(IMAGE) $(E2E_MODES)

screenshots: ## Capture the README screenshots from the built image with made-up data (docs/images/screenshots)
	./scripts/screenshots.sh $(IMAGE)

desktop-linux: ## Build the Linux desktop packages in Docker, smoke-test them and run the WebView test under Xvfb
	docker build -f apps/desktop/linux/Dockerfile --target packages --output type=local,dest=apps/desktop/dist/linux .
	docker build -f apps/desktop/linux/Dockerfile --target verify -t thingprism-desktop-verify .
	docker run --rm -v "$(CURDIR)/apps/desktop/dist/linux:/out" thingprism-desktop-verify
	docker run --rm thingprism-desktop-verify sh -c \
		'dbus-run-session -- xvfb-run -a -s "-screen 0 1280x860x24" node /opt/webview.mjs "$$(command -v thingprism-desktop)"'

version-sync: ## Copy VERSION into package.json / pyproject.toml
	node scripts/sync-version.mjs
