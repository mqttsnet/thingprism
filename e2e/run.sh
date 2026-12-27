#!/usr/bin/env bash
# Browser end-to-end verification in Docker.
#
# For each deployment mode (personal = SQLite, team = PostgreSQL):
#   1. start the stack from deploy/compose with the image under test, on its own network and volumes
#   2. read the generated setup token from the container and run the tests against the empty server
#   3. recreate the ThingPrism container on the same volumes and run what must have survived
#   4. tear the stack down, volumes included
#
# The stack's network has no way to the internet. The Playwright container joins it as `e2e-runner`
# and serves everything outside of ThingPrism there (e2e/stand-ins/): an AI service, a proxy, GitHub
# and a mail server. Stand-ins for the official programs (server/tests/fake_tools) are mounted into
# ThingPrism's container; the tests steer them through a folder both containers share. A second
# container of the image is somebody's own computer, which the tests connect to the server. Personal mode
# lets ThingPrism generate its secret key into the data volume; team mode passes THINGPRISM_SECRET_KEY.
#
# Usage: e2e/run.sh [image] [modes...]     e.g. e2e/run.sh thingprism:local personal team
#
# E2E_STACK names the Compose stacks (default thingprism-e2e), so two checkouts can run at the same
# time (each stack also gets its own node_modules volumes).
#
# E2E_ARGS passes extra Playwright arguments, e.g. to run some files while iterating (the first start
# always runs before them); E2E_DOCKER_ARGS passes arguments to the Playwright container:
#   E2E_ARGS="pools gateway" E2E_DOCKER_ARGS="--cpus 2" e2e/run.sh thingprism:local personal
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="${1:-thingprism:local}"
[ "$#" -gt 0 ] && shift
if [ "$#" -gt 0 ]; then MODES=("$@"); else MODES=(personal team); fi
PLAYWRIGHT_IMAGE="${PLAYWRIGHT_IMAGE:-mcr.microsoft.com/playwright:v1.65.2-noble}"
STACK="${E2E_STACK:-thingprism-e2e}"

# Sign-in with GitHub goes to the stand-in (as GitHub Enterprise Server) in the test container.
export THINGPRISM_GITHUB_URL=http://e2e-runner:18080
export THINGPRISM_GITHUB_CLIENT_ID=e2e-github-client THINGPRISM_GITHUB_CLIENT_SECRET=e2e-github-secret-0001
# Registration codes go to the mail server in the test container (plain SMTP, no login).
export THINGPRISM_SMTP_HOST=e2e-runner THINGPRISM_SMTP_PORT=2525 THINGPRISM_SMTP_SECURITY=none
export THINGPRISM_MAIL_FROM="ThingPrism <noreply@e2e.test>"

# Shared with the stand-ins of the official programs; ThingPrism's user in the container is another one.
E2E_SHARED="$(mktemp -d)"
export E2E_SHARED
mkdir "$E2E_SHARED/computer"
chmod 777 "$E2E_SHARED" "$E2E_SHARED/computer"

compose_file() { [ "$1" = personal ] && echo "$ROOT/deploy/compose/compose.yaml" || echo "$ROOT/deploy/compose/compose.team.yaml"; }
database() { [ "$1" = personal ] && echo sqlite || echo postgresql; }

wait_healthy() {
  for _ in $(seq 1 90); do
    if dc exec -T thingprism python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8736/api/health', timeout=2)" >/dev/null 2>&1; then
      return 0
    fi
    sleep 1
  done
  echo "ThingPrism did not become healthy" >&2
  return 1
}

# The volumes hold node_modules for Linux; the repository keeps those of the developer's own system.
MOUNTS=(-v "$ROOT:/workspace"
  -v "${STACK}-root-modules:/workspace/node_modules"
  -v "${STACK}-modules:/workspace/e2e/node_modules")

install() {
  docker run --rm ${E2E_DOCKER_ARGS:-} "${MOUNTS[@]}" -v thingprism-e2e-pnpm-store:/root/.local/share/pnpm/store \
    -e CI=1 -e npm_config_store_dir=/root/.local/share/pnpm/store -w /workspace "$PLAYWRIGHT_IMAGE" \
    bash -c "npm install -g --silent --no-fund pnpm@\$(node -p \"require('./package.json').packageManager.split('@')[1]\") \
      && { pnpm install --frozen-lockfile --filter @thingprism/e2e >/tmp/install || { cat /tmp/install >&2; exit 1; }; }"
}

run_tests() {
  local project="$1" mode="$2" token="$3"
  shift 3
  docker run --rm ${E2E_DOCKER_ARGS:-} --network "${project}_default" --network-alias e2e-runner --ipc=host \
    "${MOUNTS[@]}" -v "$E2E_SHARED:/shared" \
    -e CI=1 -e E2E_BASE_URL=http://thingprism:8736 -e E2E_DATABASE="$(database "$mode")" -e E2E_SETUP_TOKEN="$token" \
    -w /workspace/e2e "$PLAYWRIGHT_IMAGE" node_modules/.bin/playwright test "$@"
}

forget() { rm -rf "${E2E_SHARED:?}"; }
trap forget EXIT
install
for mode in "${MODES[@]}"; do
  project="${STACK}-${mode}"
  file="$(compose_file "$mode")"
  export THINGPRISM_IMAGE="$IMAGE" THINGPRISM_DB_PASSWORD="e2e-$$-db"
  if [ "$mode" = team ]; then export THINGPRISM_SECRET_KEY="e2e-$$-synthetic-secret-key"; else unset THINGPRISM_SECRET_KEY; fi
  dc() { docker compose -p "$project" -f "$file" -f "$ROOT/deploy/compose/compose.e2e.yaml" "$@"; }

  echo "=== ${mode}: start (${IMAGE})"
  dc down -v --remove-orphans >/dev/null 2>&1 || true
  # On failure: the full server log goes to e2e/logs/ (the Release workflow keeps it), the end of it here.
  trap 'mkdir -p "$ROOT/e2e/logs" && dc logs --no-color --timestamps thingprism > "$ROOT/e2e/logs/${project}.log" 2>&1 || true
    dc logs --tail 80 thingprism || true; dc down -v --remove-orphans >/dev/null 2>&1 || true; forget' EXIT
  dc up -d --quiet-pull
  wait_healthy
  token="$(dc exec -T thingprism cat /data/setup-token | tr -d '\r\n')"

  echo "=== ${mode}: from an empty server"
  # shellcheck disable=SC2086 # several arguments
  run_tests "$project" "$mode" "$token" --project=desktop --project=phone ${E2E_ARGS:-}

  echo "=== ${mode}: recreate the container on the same volumes"
  dc up -d --force-recreate --no-deps thingprism
  wait_healthy
  dc exec -T thingprism test ! -e /data/setup-token

  echo "=== ${mode}: what must have survived"
  run_tests "$project" "$mode" "" --project=survived

  dc down -v --remove-orphans >/dev/null
  trap forget EXIT
  echo "=== ${mode}: passed"
done
echo "e2e passed: ${MODES[*]}"
