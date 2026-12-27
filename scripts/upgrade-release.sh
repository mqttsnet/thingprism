#!/usr/bin/env bash
# Release gate: the candidate must take over the data of the images people run.
#
#   1. The image behind <repository>:latest. The candidate must ship each of its migrations
#      unchanged (compared by SHA-256 inside both images), then upgrade from it on SQLite
#      (personal) and PostgreSQL (team).
#   2. Every image in scripts/upgrade-from.txt, on both databases as well. One the registry no longer
#      has is skipped with a warning; network errors are retried, then fail.
#
# Usage: scripts/upgrade-release.sh <candidate-image> [repository]
set -euo pipefail

CANDIDATE="${1:?usage: scripts/upgrade-release.sh <candidate-image> [repository]}"
REPOSITORY="${2:-docker.io/mqttsnet/thingprism}"
DIR="$(cd "$(dirname "$0")" && pwd)"

warn() { if [ -n "${GITHUB_ACTIONS:-}" ]; then echo "::warning::$*"; else echo "warning: $*" >&2; fi; }

# Runs a registry command, retrying network errors. Returns 3 when the registry says the image is
# gone, so a flaky network never passes for an image that was removed.
registry() {
  local out attempt
  for attempt in 1 2 3 4; do
    if out="$("$@" 2>&1)"; then
      printf '%s\n' "$out"
      return 0
    fi
    if grep -qiE 'not found|manifest unknown' <<<"$out"; then return 3; fi
    echo "${out}" >&2
    [ "$attempt" -lt 4 ] && sleep $((attempt * 5))
  done
  return 1
}

# "<sha256>  <file>" for each migration an image ships.
migrations() {
  docker run --rm --entrypoint sh "$1" -c \
    'cd "$(python -c "import os, thingprism.migrations as m; print(os.path.dirname(m.__file__))")/versions" && sha256sum *.py' |
    sort
}

latest="$(registry docker buildx imagetools inspect "${REPOSITORY}:latest" --format '{{.Manifest.Digest}}')"
previous="${REPOSITORY}@${latest}"
echo "== latest: ${previous}"
registry docker pull -q "$previous" >/dev/null
changed="$(comm -23 <(migrations "$previous") <(migrations "$CANDIDATE"))"
if [ -n "$changed" ]; then
  echo "the candidate changes or drops migrations that ${previous} shipped:" >&2
  echo "$changed" >&2
  exit 1
fi
echo "ok: the candidate ships every migration of latest unchanged"
for mode in personal team; do "$DIR/upgrade.sh" "$previous" "$CANDIDATE" "$mode" </dev/null; done

while read -r digest note <&3; do
  [ "$digest" = "$latest" ] && continue
  image="${REPOSITORY}@${digest}"
  status=0
  registry docker pull -q "$image" >/dev/null || status=$?
  if [ "$status" = 3 ]; then
    warn "skipping ${digest} (${note}): the registry no longer has it"
    continue
  elif [ "$status" != 0 ]; then
    echo "could not pull ${image}" >&2
    exit 1
  fi
  echo "== ${note}"
  for mode in personal team; do "$DIR/upgrade.sh" "$image" "$CANDIDATE" "$mode" </dev/null; done
done 3< <(grep -Ev '^[[:space:]]*(#|$)' "$DIR/upgrade-from.txt")
echo "upgrade rehearsals passed for ${CANDIDATE}"
