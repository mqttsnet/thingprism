#!/usr/bin/env bash
# Upgrade rehearsal: an installation of an older image (0.1.0 or later) is taken over by the newer one, on
# the same volume. What is looked at in each step is in upgrade_check.py.
#
#   1. FROM   is set up and used: something of everything that people can keep there
#   2. TO     does not get through its migrations: killed half way, without room for the backup, then with
#             something in their way, when it says so and stops. The database stays as it was, however
#             often it is tried
#   3. TO     takes over: everything is there, field by field, works, and it can be written to
#   4. FROM   comes back to what was saved before the upgrade, and everything is there again
#
# Steps 2 and 4 are left out when both images have the same schema.
#
#   personal  SQLite in the data volume (deploy/compose/compose.yaml), saved by the server
#   team      PostgreSQL in its own container (deploy/compose/compose.team.yaml), saved with pg_dump
#
# The containers are in a network without a way out: nothing reaches a real service.
#
# Usage: scripts/upgrade.sh <from-image> [to-image] [personal|team]
set -euo pipefail

FROM="${1:?usage: scripts/upgrade.sh <from-image> [to-image] [personal|team]}"
TO="${2:-thingprism:local}"
MODE="${3:-personal}"
NAME="thingprism-upgrade-$$"
VOLUME="${NAME}-data"
CHECK="$(dirname "$0")/upgrade_check.py"
WORK="$(mktemp -d)"
ARGS=(--network "${NAME}-net" -v "${VOLUME}:/data")

cleanup() {
  docker rm -f "$NAME" "${NAME}-pg" >/dev/null 2>&1 || true
  docker volume rm "$VOLUME" "${VOLUME}-pg" >/dev/null 2>&1 || true
  docker network rm "${NAME}-net" >/dev/null 2>&1 || true
  rm -rf "${WORK:?}"
}
trap cleanup EXIT

docker network create --internal "${NAME}-net" >/dev/null
case "$MODE" in
  personal) ;;
  team)
    docker run -d --name "${NAME}-pg" --network "${NAME}-net" -v "${VOLUME}-pg:/var/lib/postgresql/data" \
      -e POSTGRES_USER=thingprism -e POSTGRES_PASSWORD=upgrade -e POSTGRES_DB=thingprism \
      postgres:17-alpine >/dev/null
    for _ in $(seq 1 60); do
      # Over TCP: the server that initializes the database answers on its socket only.
      if docker exec "${NAME}-pg" pg_isready -h 127.0.0.1 -U thingprism >/dev/null 2>&1; then break; fi
      sleep 1
    done
    ARGS+=(-e "THINGPRISM_DATABASE_URL=postgresql+psycopg://thingprism:upgrade@${NAME}-pg:5432/thingprism")
    ;;
  *) echo "mode must be personal or team, not ${MODE}" >&2; exit 2 ;;
esac

# run <image> [docker arguments...]
run() {
  local image="$1"
  shift
  docker run -d --name "$NAME" "${ARGS[@]}" "$@" "$image" >/dev/null
}

# Starts an image and waits until it answers.
start() {
  run "$1"
  for _ in $(seq 1 90); do
    if docker exec "$NAME" python -c \
      'import urllib.request; urllib.request.urlopen("http://127.0.0.1:8736/api/health", timeout=5)' \
      >/dev/null 2>&1; then return 0; fi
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

# expect <what> <text>: what it said when it gave up has this in it, and no traceback.
expect() {
  if ! grep -q "$1" <<<"$2" || grep -q Traceback <<<"$2"; then
    echo "$2"
    echo "expected a message that helps (\"$1\"), not a traceback" >&2
    exit 1
  fi
}

stop() { docker rm -f "$NAME" >/dev/null; }

# A step of upgrade_check.py: inside the running container, or in one of its own that starts no server.
inside() {
  docker exec -i "$NAME" python - "$1" <"$CHECK" && return 0
  docker logs --tail 60 "$NAME"
  exit 1
}
# --init: the first process of a container cannot be killed from inside.
beside() { docker run --rm -i --init "${ARGS[@]}" "$1" python - "$2" <"$CHECK"; }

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
  if [ "$MODE" = personal ]; then
    said="$(start_in_vain "$TO" --tmpfs /data/backups:size=8k,uid=10001,mode=700)"
    expect "could not be backed up" "$said"
    expect "Nothing was changed" "$said"
    echo "ok: without room for the backup it stops and says: $(grep "could not be backed up" <<<"$said")"
  fi
  for _ in 1 2 3; do said="$(start_in_vain "$TO")"; done
  expect "The database is as it was before" "$said"
  echo "ok: it stops and says: $(grep -A1 "The database is as it was before" <<<"$said" | tail -2 | tr '\n' ' ')"
  beside "$TO" unblock
fi

echo "== ${MODE}: ${TO}"
start "$TO"
inside verify
stop

if [ "$blocked" = yes ]; then
  echo "== ${MODE}: back to ${FROM}, with what was saved"
  if [ "$MODE" = team ]; then
    docker exec "${NAME}-pg" psql -qU thingprism -v ON_ERROR_STOP=1 -c 'DROP SCHEMA public CASCADE' -c 'CREATE SCHEMA public' thingprism 2>/dev/null
    docker exec -i "${NAME}-pg" psql -qU thingprism -v ON_ERROR_STOP=1 thingprism <"${WORK}/saved.sql" >/dev/null
  else
    docker run --rm "${ARGS[@]}" "$TO" sh -c \
      'cp "$(ls /data/backups/*.sqlite3 | head -1)" /data/thingprism.db && rm -f /data/thingprism.db-wal /data/thingprism.db-shm'
  fi
  start "$FROM"
  inside returned
fi
echo "upgrade from ${FROM} to ${TO} (${MODE}) passed"
