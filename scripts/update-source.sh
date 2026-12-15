#!/usr/bin/env bash
# Update a source checkout of ThingPrism to a release and rebuild it. Data is not touched: it is in
# the Docker volume, or in THINGPRISM_DATA_DIR (./.data by default) for a native run. Migrations run
# when the new version starts, after a SQLite backup; on PostgreSQL take a pg_dump first.
#
#   scripts/update-source.sh             the newest release
#   scripts/update-source.sh v0.0.6      a given release
#   scripts/update-source.sh --preview   the newest release, release candidates included
#   scripts/update-source.sh --native    rebuild for `thingprism all` (uv + pnpm), not the image
#
# Only moves forward along the releases: a checkout that is past the release, or on a branch with
# commits of its own, is left alone (its database may have migrations the release does not know).
set -euo pipefail

# Everything runs from this function: checking out a release rewrites this file while it runs.
main() {
  local target="" preview=0 native=0 remote="${THINGPRISM_REMOTE:-origin}"
  for arg in "$@"; do
    case "$arg" in
      --preview) preview=1 ;;
      --native) native=1 ;;
      -h | --help)
        sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'
        return 0
        ;;
      -*) die "unknown option $arg (see --help)" ;;
      *) target="v${arg#v}" ;;
    esac
  done
  cd "$(dirname "$0")/.."

  if ! git rev-parse --git-dir >/dev/null 2>&1; then
    die "$(pwd) is not a git checkout. With a source archive, unpack the new release into a new
directory and move the .data directory across (or point THINGPRISM_DATA_DIR at the old one)."
  fi
  if ! git diff --quiet HEAD -- 2>/dev/null; then
    die "tracked files have local changes. Commit or stash them first (git status shows them)."
  fi

  echo "Fetching releases from $remote…"
  git fetch --quiet --tags --force "$remote"
  if [ -z "$target" ]; then
    target="$(newest_release "$preview")"
    [ -n "$target" ] || die "no release tags found on $remote"
  fi
  git rev-parse --quiet --verify "refs/tags/$target^{commit}" >/dev/null || die "there is no release $target"

  local current here there
  current="$(cat VERSION)"
  here="$(git rev-parse HEAD)"
  there="$(git rev-parse "$target^{commit}")"
  if [ "$here" = "$there" ]; then
    echo "Already on $target."
  elif git merge-base --is-ancestor "$there" "$here"; then
    die "this checkout ($current, $(git describe --tags --always)) is already past $target.
Going back is not supported: the database may have migrations $target does not know."
  elif ! git merge-base --is-ancestor "$here" "$there"; then
    die "this checkout has commits that are not in $target ($(git rev-parse --abbrev-ref HEAD)).
Its database may have migrations $target does not know. Compare with: git log --oneline $target..HEAD"
  else
    echo "Updating $current → ${target#v}…"
    git -c advice.detachedHead=false checkout --quiet --detach "$target"
  fi

  if [ "$native" = 1 ]; then
    rebuild_native
  else
    rebuild_image
  fi
}

die() {
  echo "update-source: $*" >&2
  exit 1
}

# The newest vX.Y.Z tag (with --preview, vX.Y.Z-rc.N too); a release sorts after its candidates.
newest_release() {
  local pattern='^v[0-9]+\.[0-9]+\.[0-9]+$'
  [ "$1" = 1 ] && pattern='^v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.]+)?$'
  git -c versionsort.suffix=- tag --list 'v*' --sort=-v:refname | grep -E "$pattern" | head -n 1 || true
}

rebuild_image() {
  echo "Building thingprism:local…"
  make image IMAGE=thingprism:local
  local personal
  personal="$(docker compose -f deploy/compose/compose.yaml ps -q thingprism 2>/dev/null || true)"
  if [ -n "$personal" ] && [ "$(docker inspect -f '{{.Config.Image}}' "$personal")" = "thingprism:local" ]; then
    echo "Restarting personal mode on the new image (SQLite is backed up to /data/backups first)…"
    make up
    return
  fi
  cat <<'EOF'
Built thingprism:local. Restart ThingPrism on it:
  personal mode:  make up
  team mode:      take a pg_dump, then
                  THINGPRISM_IMAGE=thingprism:local docker compose -f deploy/compose/compose.team.yaml up -d
Remote runners run the published image: update them to the same version (see the 执行节点 page).
EOF
}

rebuild_native() {
  command -v uv >/dev/null || die "uv is not installed (https://docs.astral.sh/uv/)"
  command -v pnpm >/dev/null || die "pnpm is not installed (corepack enable)"
  echo "Installing the server's dependencies…"
  (cd server && uv sync --frozen --no-dev)
  echo "Building the web app and the phone app…"
  pnpm install --frozen-lockfile
  pnpm --filter '@thingprism/phone...' build
  cat <<EOF
Done. Restart ThingPrism from the directory it ran in before (its data is in ./.data there unless
THINGPRISM_DATA_DIR says otherwise):
  THINGPRISM_WEB_DIST=$(pwd)/apps/web/dist uv run --project $(pwd)/server thingprism all
Migrations run when it starts; SQLite is backed up to the data directory's backups/ first.
EOF
}

main "$@"
exit
