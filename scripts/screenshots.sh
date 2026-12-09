#!/usr/bin/env bash
# The README screenshots: start the image in personal mode on a throwaway volume, with the stand-in
# platform sites, let e2e/screenshots/readme.spec.ts make up a workspace and capture the main pages
# into docs/images/screenshots/. Usage: scripts/screenshots.sh [image]
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="${1:-thingprism:local}"
PLAYWRIGHT_IMAGE="${PLAYWRIGHT_IMAGE:-mcr.microsoft.com/playwright:v1.65.2-noble}"
PROJECT=thingprism-shots
PORT="${SCREENSHOTS_PORT:-18743}"

export THINGPRISM_IMAGE="$IMAGE" THINGPRISM_PORT="$PORT"
dc() { docker compose -p "$PROJECT" -f "$ROOT/deploy/compose/compose.yaml" -f "$ROOT/deploy/compose/compose.e2e.yaml" "$@"; }

dc down -v --remove-orphans >/dev/null 2>&1 || true
trap 'dc down -v --remove-orphans >/dev/null 2>&1 || true' EXIT
dc up -d --quiet-pull
for _ in $(seq 1 90); do
  curl -fsS "http://127.0.0.1:${PORT}/api/health" 2>/dev/null | grep -q '"status":"ok"' && break
  sleep 1
done
token="$(dc exec -T thingprism cat /data/setup-token | tr -d '\r\n')"
mkdir -p "$ROOT/docs/images/screenshots"

docker run --rm --network "${PROJECT}_default" --ipc=host \
  -v "$ROOT:/workspace" \
  -v thingprism-e2e-root-modules:/workspace/node_modules \
  -v thingprism-e2e-modules:/workspace/e2e/node_modules \
  -v thingprism-e2e-pnpm-store:/root/.local/share/pnpm/store \
  -e CI=1 -e npm_config_store_dir=/root/.local/share/pnpm/store -e TZ=Asia/Shanghai \
  -e E2E_BASE_URL=http://thingprism:8736 \
  -e E2E_SETUP_TOKEN="$token" \
  -e E2E_MOCK_PLATFORMS=http://mock-platforms:9100 \
  -w /workspace "$PLAYWRIGHT_IMAGE" \
  bash -c "npm install -g --silent --no-fund pnpm@\$(node -p \"require('./package.json').packageManager.split('@')[1]\") \
    && pnpm install --frozen-lockfile --filter @thingprism/e2e >/dev/null \
    && cd e2e && npx playwright test -c screenshots.config.ts"
echo "screenshots: docs/images/screenshots/"
