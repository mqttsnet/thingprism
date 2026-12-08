#!/usr/bin/env bash
# Smoke-test a built image: non-root, migrates an empty volume, serves /api/health and the SPA,
# survives a restart on the same volume. Usage: scripts/smoke.sh [image]
set -euo pipefail

IMAGE="${1:-thingprism:local}"
NAME="thingprism-smoke-$$"
VOLUME="${NAME}-data"
PORT="${SMOKE_PORT:-18736}"

cleanup() {
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  docker volume rm "$VOLUME" >/dev/null 2>&1 || true
}
trap cleanup EXIT

start() {
  docker run -d --name "$NAME" -p "127.0.0.1:${PORT}:8736" -v "${VOLUME}:/data" "$IMAGE" >/dev/null
  for _ in $(seq 1 60); do
    if curl -fsS "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  docker logs "$NAME"
  echo "health check did not pass" >&2
  exit 1
}

start
health="$(curl -fsS "http://127.0.0.1:${PORT}/api/health")"
echo "health: ${health}"
grep -q '"status":"ok"' <<<"$health"
curl -fsS "http://127.0.0.1:${PORT}/w/anything" | grep -q '<div id="app">'
curl -fsS "http://127.0.0.1:${PORT}/api/setup" | grep -q '"required":true'
[ "$(docker exec "$NAME" id -u)" = "10001" ]
docker exec "$NAME" test -s /data/setup-token
docker exec "$NAME" test -f /data/thingprism.db

docker rm -f "$NAME" >/dev/null
start
echo "restart on same volume: ok"
echo "smoke test passed for ${IMAGE}"
