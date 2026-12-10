#!/usr/bin/env bash
# Upgrade rehearsal: data written by an older image must survive the newer one on the same volume.
# Seeds a work with a picture, a revision and a model key through the API of FROM, swaps the
# container for TO and checks migrations, the backup, content, files and sealed keys, and that the
# upgraded data can still be written.
#
#   personal  SQLite in the data volume (deploy/compose/compose.yaml)
#   team      PostgreSQL in its own container (deploy/compose/compose.team.yaml)
#
# Usage: scripts/upgrade.sh <from-image> [to-image] [personal|team]
set -euo pipefail

FROM="${1:?usage: scripts/upgrade.sh <from-image> [to-image] [personal|team]}"
TO="${2:-thingprism:local}"
MODE="${3:-personal}"
NAME="thingprism-upgrade-$$"
VOLUME="${NAME}-data"
PORT="${UPGRADE_PORT:-18737}"
CHECK="$(dirname "$0")/upgrade_check.py"
DB_ARGS=()

cleanup() {
  docker rm -f "$NAME" "${NAME}-pg" >/dev/null 2>&1 || true
  docker volume rm "$VOLUME" "${VOLUME}-pg" >/dev/null 2>&1 || true
  docker network rm "${NAME}-net" >/dev/null 2>&1 || true
}
trap cleanup EXIT

case "$MODE" in
  personal) ;;
  team)
    docker network create "${NAME}-net" >/dev/null
    docker run -d --name "${NAME}-pg" --network "${NAME}-net" -v "${VOLUME}-pg:/var/lib/postgresql/data" \
      -e POSTGRES_USER=thingprism -e POSTGRES_PASSWORD=upgrade -e POSTGRES_DB=thingprism \
      postgres:17-alpine >/dev/null
    for _ in $(seq 1 60); do
      if docker exec "${NAME}-pg" pg_isready -U thingprism >/dev/null 2>&1; then break; fi
      sleep 1
    done
    DB_ARGS=(--network "${NAME}-net"
      -e "THINGPRISM_DATABASE_URL=postgresql+psycopg://thingprism:upgrade@${NAME}-pg:5432/thingprism")
    ;;
  *) echo "mode must be personal or team, not ${MODE}" >&2; exit 2 ;;
esac

start() {
  docker run -d --name "$NAME" -p "127.0.0.1:${PORT}:8736" -v "${VOLUME}:/data" ${DB_ARGS[@]+"${DB_ARGS[@]}"} "$1" >/dev/null
  for _ in $(seq 1 90); do
    if curl -fsS "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  docker logs "$NAME"
  echo "health check did not pass for $1" >&2
  exit 1
}

echo "== ${MODE}: ${FROM}"
start "$FROM"
docker exec -i "$NAME" python - seed <"$CHECK"
docker rm -f "$NAME" >/dev/null

echo "== ${MODE}: ${TO}"
start "$TO"
docker exec -i "$NAME" python - verify <"$CHECK"
echo "upgrade from ${FROM} to ${TO} (${MODE}) passed"
