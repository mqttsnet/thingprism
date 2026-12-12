#!/usr/bin/env bash
# Browser end-to-end verification in Docker.
#
# For each deployment mode (personal = SQLite, team = PostgreSQL):
#   1. start the stack from deploy/compose with the image under test, on its own port and volumes
#   2. read the generated setup token from the container and run the @fresh browser tests
#   3. recreate the ThingPrism container on the same volumes and run the @persisted tests
#   4. tear the stack down, volumes included
#
# The Playwright container joins the stack's network as `e2e-runner`; the tests serve a scripted
# model, search service, GitHub and mail server there (e2e/tests/mock-services.ts).
# deploy/compose/compose.e2e.yaml adds stand-in platform sites (tools/mock-platforms) as
# `mock-platforms`, which accounts log in and publish to. Personal mode lets ThingPrism generate its
# secret key into the data volume; team mode passes THINGPRISM_SECRET_KEY.
#
# Usage: e2e/run.sh [image] [modes...]     e.g. e2e/run.sh thingprism:local personal team
#
# E2E_STACK names the Compose stacks (default thingprism-e2e) and E2E_PORT is the first host port
# (default 18741, team mode takes the next), so two checkouts can run at the same time (each stack
# also gets its own node_modules volumes):
#   E2E_STACK=thingprism-e2e-b E2E_PORT=18751 e2e/run.sh thingprism:local
#
# E2E_ARGS passes extra Playwright arguments, e.g. to run some files while iterating (the
# first-run setup in workbench.spec.ts has to be among them):
#   E2E_ARGS="tests/workbench.spec.ts tests/writing-variants.spec.ts" e2e/run.sh thingprism:local personal
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="${1:-thingprism:local}"
[ "$#" -gt 0 ] && shift
if [ "$#" -gt 0 ]; then MODES=("$@"); else MODES=(personal team); fi
PLAYWRIGHT_IMAGE="${PLAYWRIGHT_IMAGE:-mcr.microsoft.com/playwright:v1.65.2-noble}"

# Sign-in with GitHub goes to the scripted GitHub (as GitHub Enterprise Server) in the test container.
export THINGPRISM_GITHUB_URL=http://e2e-runner:18080
export THINGPRISM_GITHUB_CLIENT_ID=e2e-github-client THINGPRISM_GITHUB_CLIENT_SECRET=e2e-github-secret-0001
# Registration codes go to the mail server in the test container (plain SMTP, no login).
export THINGPRISM_SMTP_HOST=e2e-runner THINGPRISM_SMTP_PORT=2525 THINGPRISM_SMTP_SECURITY=none
export THINGPRISM_MAIL_FROM="ThingPrism <noreply@e2e.test>"

compose_file() { [ "$1" = personal ] && echo "$ROOT/deploy/compose/compose.yaml" || echo "$ROOT/deploy/compose/compose.team.yaml"; }
STACK="${E2E_STACK:-thingprism-e2e}"
PORT_BASE="${E2E_PORT:-18741}"
host_port() { [ "$1" = personal ] && echo "$PORT_BASE" || echo $((PORT_BASE + 1)); }
database() { [ "$1" = personal ] && echo sqlite || echo postgresql; }

wait_healthy() {
  local port="$1"
  for _ in $(seq 1 90); do
    if curl -fsS "http://127.0.0.1:${port}/api/health" 2>/dev/null | grep -q '"status":"ok"'; then return 0; fi
    sleep 1
  done
  echo "ThingPrism did not become healthy on port ${port}" >&2
  return 1
}

run_tests() {
  local project="$1" mode="$2" grep="$3" token="${4:-}"
  docker run --rm --network "${project}_default" --network-alias e2e-runner --ipc=host \
    -v "$ROOT:/workspace" \
    -v "${STACK}-root-modules:/workspace/node_modules" \
    -v "${STACK}-modules:/workspace/e2e/node_modules" \
    -v thingprism-e2e-pnpm-store:/root/.local/share/pnpm/store \
    -e CI=1 -e npm_config_store_dir=/root/.local/share/pnpm/store \
    -e E2E_BASE_URL=http://thingprism:8736 \
    -e E2E_DATABASE="$(database "$mode")" \
    -e E2E_SETUP_TOKEN="$token" \
    -e E2E_MOCK_PLATFORMS=http://mock-platforms:9100 \
    -w /workspace "$PLAYWRIGHT_IMAGE" \
    bash -c "npm install -g --silent --no-fund pnpm@\$(node -p \"require('./package.json').packageManager.split('@')[1]\") \
      && pnpm install --frozen-lockfile --filter @thingprism/e2e >/dev/null \
      && cd e2e && npx playwright test --grep '$grep' ${E2E_ARGS:-}"
}

for mode in "${MODES[@]}"; do
  project="${STACK}-${mode}"
  file="$(compose_file "$mode")"
  port="$(host_port "$mode")"
  export THINGPRISM_IMAGE="$IMAGE" THINGPRISM_PORT="$port" THINGPRISM_DB_PASSWORD="e2e-$$-db"
  if [ "$mode" = team ]; then export THINGPRISM_SECRET_KEY="e2e-$$-synthetic-secret-key"; else unset THINGPRISM_SECRET_KEY; fi
  dc() { docker compose -p "$project" -f "$file" -f "$ROOT/deploy/compose/compose.e2e.yaml" "$@"; }

  echo "=== ${mode}: start (${IMAGE}, port ${port})"
  dc down -v --remove-orphans >/dev/null 2>&1 || true
  # On failure: the full server log goes to e2e/logs/ (the Release workflow keeps it), the end of it here.
  trap 'mkdir -p "$ROOT/e2e/logs" && dc logs --no-color --timestamps thingprism > "$ROOT/e2e/logs/${project}.log" 2>&1 || true
    dc logs --tail 80 thingprism || true; dc down -v --remove-orphans >/dev/null 2>&1 || true' EXIT
  dc up -d --quiet-pull
  wait_healthy "$port"
  token="$(dc exec -T thingprism cat /data/setup-token | tr -d '\r\n')"

  echo "=== ${mode}: @fresh"
  run_tests "$project" "$mode" "@fresh" "$token"

  echo "=== ${mode}: recreate container on the same volumes"
  dc up -d --force-recreate --no-deps thingprism
  wait_healthy "$port"
  dc exec -T thingprism test ! -e /data/setup-token

  echo "=== ${mode}: @persisted"
  run_tests "$project" "$mode" "@persisted"

  dc down -v --remove-orphans >/dev/null
  trap - EXIT
  echo "=== ${mode}: passed"
done
echo "e2e passed: ${MODES[*]}"
