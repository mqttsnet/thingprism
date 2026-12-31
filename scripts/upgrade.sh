#!/usr/bin/env bash
# Upgrade rehearsal: an installation of an older image is taken over by the newer one, on the same
# volume. What is looked at in each step is in upgrade_check.py.
#
#   1. FROM   is set up and used: people, invitations, a mail server and what else that version had
#   2. TO     does not get through its migrations: killed half way, without room for the backup, then with
#             something in their way, when it says so and stops. The database stays as it was, however
#             often it is tried
#   3. TO     takes over: people, their workspaces and mail servers are there, and it can be written to
#   4. FROM   comes back to what was saved before the upgrade, and everything is there again
#
# Steps 2 and 4 are left out when both images have the same schema.
#
#   personal  SQLite in the data volume (deploy/compose/compose.yaml), saved by the server
#   team      PostgreSQL in its own container (deploy/compose/compose.team.yaml), saved by the server
#             where it does so by itself, else with pg_dump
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
WORK="$(mktemp -d)"
DB_ARGS=()

cleanup() {
  docker rm -f "$NAME" "${NAME}-pg" >/dev/null 2>&1 || true
  docker volume rm "$VOLUME" "${VOLUME}-pg" >/dev/null 2>&1 || true
  docker network rm "${NAME}-net" >/dev/null 2>&1 || true
  rm -rf "${WORK:?}"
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
      # Over TCP: the server that initializes the database answers on its socket only.
      if docker exec "${NAME}-pg" pg_isready -h 127.0.0.1 -U thingprism >/dev/null 2>&1; then break; fi
      sleep 1
    done
    DB_ARGS=(--network "${NAME}-net"
      -e "THINGPRISM_DATABASE_URL=postgresql+psycopg://thingprism:upgrade@${NAME}-pg:5432/thingprism")
    ;;
  *) echo "mode must be personal or team, not ${MODE}" >&2; exit 2 ;;
esac

# run <image> [docker arguments...]
run() {
  local image="$1"
  shift
  docker run -d --name "$NAME" -p "127.0.0.1:${PORT}:8736" -v "${VOLUME}:/data" ${DB_ARGS[@]+"${DB_ARGS[@]}"} "$@" "$image" >/dev/null
}

# Starts an image and waits until it answers.
start() {
  run "$1"
  for _ in $(seq 1 90); do
    if curl -fsS "http://127.0.0.1:${PORT}/api/health" >/dev/null 2>&1; then return 0; fi
    sleep 1
  done
  docker logs "$NAME"
  echo "health check did not pass for $1" >&2
  exit 1
}

# start_in_vain <image> [docker arguments...]: one that must give up. Prints what it said.
start_in_vain() {
  run "$@"
  for _ in $(seq 1 90); do
    [ "$(docker inspect -f '{{.State.Running}}' "$NAME")" = false ] && break
    sleep 1
  done
  if [ "$(docker inspect -f '{{.State.Running}} {{.State.ExitCode}}' "$NAME")" != "false 3" ]; then
    docker logs "$NAME"
    echo "$1 should have stopped with exit code 3" >&2
    exit 1
  fi
  docker logs "$NAME" 2>&1
  docker rm "$NAME" >/dev/null
}

stop() { docker rm -f "$NAME" >/dev/null; }

# A step of upgrade_check.py: inside the running container, or in one of its own that starts no server.
inside() { docker exec -i "$NAME" python - "$1" <"$CHECK"; }
# --init: the first process of a container cannot be killed from inside.
beside() { docker run --rm -i --init -v "${VOLUME}:/data" ${DB_ARGS[@]+"${DB_ARGS[@]}"} "$1" python - "$2" <"$CHECK"; }

echo "== ${MODE}: ${FROM}"
start "$FROM"
inside seed
stop
if [ "$MODE" = team ]; then docker exec "${NAME}-pg" pg_dump -U thingprism --clean --if-exists thingprism >"${WORK}/saved.sql"; fi

echo "== ${MODE}: ${TO}, which does not get through"
beside "$TO" kill && killed=0 || killed=$?
if [ "$killed" != 0 ] && [ "$killed" != 137 ]; then echo "expected the migrations to be killed" >&2; exit 1; fi
found="$(beside "$TO" block)"
echo "$found"
if grep -q '^blocked: ' <<<"$found"; then blocked=yes; else blocked=no; fi
if [ "$blocked" = yes ]; then
  said="$(start_in_vain "$TO" --tmpfs /data/backups:size=8k,uid=10001,mode=700)"
  if grep -q "could not be backed up" <<<"$said"; then
    if ! grep -q "Nothing was changed" <<<"$said" || grep -q Traceback <<<"$said"; then
      echo "$said"
      echo "expected a message that helps, not a traceback" >&2
      exit 1
    fi
    echo "ok: without room for the backup it stops and says: $(grep "could not be backed up" <<<"$said")"
  elif [ "$MODE" = personal ]; then
    echo "$said"
    echo "expected it to stop without a backup" >&2
    exit 1
  fi
  for _ in 1 2 3; do said="$(start_in_vain "$TO")"; done
  if ! grep -q "The database is as it was before" <<<"$said" || grep -q Traceback <<<"$said"; then
    echo "$said"
    echo "expected a message that helps, not a traceback" >&2
    exit 1
  fi
  echo "ok: it stops and says: $(grep -A1 "The database is as it was before" <<<"$said" | tail -2 | tr '\n' ' ')"
  beside "$TO" unblock
fi

echo "== ${MODE}: ${TO}"
start "$TO"
docker logs "$NAME" >"${WORK}/started" 2>&1
inside verify
stop

if [ "$blocked" = yes ]; then
  echo "== ${MODE}: back to ${FROM}, with what was saved"
  # The preview images had tables of their own that the backup leaves out, and says so.
  saved="$(docker run --rm -v "${VOLUME}:/data" "$TO" sh -c 'ls /data/backups/[0-9]*Z-*.tar.gz 2>/dev/null | head -1')"
  if [ "$MODE" = team ] && [ -n "$saved" ] && ! grep -q "Not in the backup" "${WORK}/started"; then
    docker run --rm -v "${VOLUME}:/data" "${DB_ARGS[@]}" "$TO" thingprism restore --replace --no-upgrade "$saved"
  elif [ "$MODE" = team ]; then
    docker exec "${NAME}-pg" psql -qU thingprism -v ON_ERROR_STOP=1 -c 'DROP SCHEMA public CASCADE' -c 'CREATE SCHEMA public' thingprism 2>/dev/null
    docker exec -i "${NAME}-pg" psql -qU thingprism -v ON_ERROR_STOP=1 thingprism <"${WORK}/saved.sql" >/dev/null
  else
    docker run --rm -v "${VOLUME}:/data" "$TO" sh -c \
      'cp "$(ls /data/backups/*.sqlite3 | head -1)" /data/thingprism.db && rm -f /data/thingprism.db-wal /data/thingprism.db-shm'
  fi
  start "$FROM"
  inside returned
fi
echo "upgrade from ${FROM} to ${TO} (${MODE}) passed"
