#!/usr/bin/env bash
# Upgrade rehearsal: data written by an older image must survive the newer one on the same volume.
# Seeds a work with a picture, a revision and a model key through the API of FROM, swaps the
# container for TO and checks migrations, the backup, content, files and sealed keys.
# Usage: scripts/upgrade.sh <from-image> [to-image]
set -euo pipefail

FROM="${1:?usage: scripts/upgrade.sh <from-image> [to-image]}"
TO="${2:-thingprism:local}"
NAME="thingprism-upgrade-$$"
VOLUME="${NAME}-data"
PORT="${UPGRADE_PORT:-18737}"
CHECK="$(dirname "$0")/upgrade_check.py"

cleanup() {
  docker rm -f "$NAME" >/dev/null 2>&1 || true
  docker volume rm "$VOLUME" >/dev/null 2>&1 || true
}
trap cleanup EXIT

start() {
  docker run -d --name "$NAME" -p "127.0.0.1:${PORT}:8736" -v "${VOLUME}:/data" "$1" >/dev/null
  for _ in $(seq 1 90); do
    if curl -fsS "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  docker logs "$NAME"
  echo "health check did not pass for $1" >&2
  exit 1
}

echo "== ${FROM}"
start "$FROM"
docker exec -i "$NAME" python - seed <"$CHECK"
docker rm -f "$NAME" >/dev/null

echo "== ${TO}"
start "$TO"
docker exec -i "$NAME" python - verify <"$CHECK"
echo "upgrade from ${FROM} to ${TO} passed"
