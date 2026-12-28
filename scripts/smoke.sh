#!/usr/bin/env bash
# Smoke-test a built image: non-root, migrates an empty volume, serves /api/health and the SPA,
# survives a restart on the same volume, backs up and restores. Usage: scripts/smoke.sh [image]
set -euo pipefail

IMAGE="${1:-thingprism:local}"
NAME="thingprism-smoke-$$"
VOLUME="${NAME}-data"
RESTORED="${NAME}-restored-data"
PORT="${SMOKE_PORT:-18736}"
WORK="$(mktemp -d)"

cleanup() {
  docker rm -f "$NAME" "${NAME}-restored" >/dev/null 2>&1 || true
  docker volume rm "$VOLUME" "$RESTORED" >/dev/null 2>&1 || true
  rm -rf "$WORK"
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
# Nobody gets anywhere without a key: the gateway's addresses are there and refuse.
[ "$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${PORT}/v1/models")" = 401 ]
[ "$(curl -s -o /dev/null -w '%{http_code}' -X POST "http://127.0.0.1:${PORT}/mcp" -H 'content-type: application/json' -d '{}')" = 401 ]
docker exec "$NAME" test -f /data/thingprism.db

docker rm -f "$NAME" >/dev/null
start
echo "restart on same volume: ok"

# A backup of the running server, through standard output, restores into a new volume (not under
# the live server, which holds the data folder) and the restored installation starts.
docker exec "$NAME" thingprism backup -o - >"${WORK}/backup.tar.gz"
if docker exec -i "$NAME" thingprism restore - <"${WORK}/backup.tar.gz" 2>"${WORK}/refused.txt"; then
  echo "restore ran under a live server" >&2
  exit 1
fi
grep -q "先停止服务" "${WORK}/refused.txt"
docker run --rm -i -v "${RESTORED}:/data" "$IMAGE" thingprism restore - <"${WORK}/backup.tar.gz" >/dev/null
docker run -d --name "${NAME}-restored" -p "127.0.0.1:$((PORT + 1)):8736" -v "${RESTORED}:/data" "$IMAGE" >/dev/null
for _ in $(seq 1 60); do
  if curl -fsS "http://127.0.0.1:$((PORT + 1))/api/health" 2>/dev/null | grep -q '"status":"ok"'; then break; fi
  sleep 1
done
curl -fsS "http://127.0.0.1:$((PORT + 1))/api/health" | grep -q '"status":"ok"'
docker exec "${NAME}-restored" test -s /data/secret-key
echo "backup and restore: ok"

# A database from a build this image does not know (a downgrade, another branch): the server says
# so and exits instead of migrating, and restarting it again and again takes no backups.
docker exec "$NAME" python -c "import sqlite3; c = sqlite3.connect('/data/thingprism.db'); c.execute(\"UPDATE alembic_version SET version_num = '9999'\"); c.commit()"
for attempt in 1 2 3; do
  docker rm -f "$NAME" >/dev/null
  docker run -d --name "$NAME" -v "${VOLUME}:/data" "$IMAGE" >/dev/null
  for _ in $(seq 1 60); do
    [ "$(docker inspect -f '{{.State.Running}}' "$NAME")" = false ] && break
    sleep 1
  done
  [ "$(docker inspect -f '{{.State.ExitCode}}' "$NAME")" = 3 ] || { docker logs "$NAME"; echo "attempt ${attempt}: expected exit code 3" >&2; exit 1; }
done
logs="$(docker logs "$NAME" 2>&1)"
grep -q "Database schema revision '9999' is not part of this build's migration history" <<<"$logs"
if grep -q Traceback <<<"$logs"; then echo "$logs"; echo "expected a message, not a traceback" >&2; exit 1; fi
[ -z "$(docker run --rm -v "${VOLUME}:/data" --entrypoint sh "$IMAGE" -c 'ls -A /data/backups 2>/dev/null')" ]
echo "unknown schema: refused with a message, no backups: ok"
echo "smoke test passed for ${IMAGE}"
