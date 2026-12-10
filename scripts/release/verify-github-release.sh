#!/usr/bin/env bash
# Read a GitHub release back and compare it with the files that were meant to be on it.
#
#   scripts/release/verify-github-release.sh <tag> <dir>            # the draft, through the API
#   scripts/release/verify-github-release.sh <tag> <dir> --public   # ... and as users get it
#
# Every file in <dir> must be on the release with the same size and SHA-256 (GitHub's asset digest),
# and the release must have no other file. With --public, the release must be published, its tag
# must point at $EXPECTED_COMMIT (when set), each file must download from the public URL, and the
# public SHA256SUMS.txt must equal the one in <dir>.
#
# Needs gh (GH_TOKEN), jq, curl, sha256sum. GITHUB_REPOSITORY names the repository (owner/name).
set -euo pipefail

TAG="${1:?usage: verify-github-release.sh <tag> <dir> [--public]}"
DIR="${2:?usage: verify-github-release.sh <tag> <dir> [--public]}"
PUBLIC="${3:-}"
REPO="${GITHUB_REPOSITORY:?set GITHUB_REPOSITORY=owner/name}"

fail() {
  if [ -n "${GITHUB_ACTIONS:-}" ]; then echo "::error::$*"; else echo "error: $*" >&2; fi
  exit 1
}

release="$(gh release view "$TAG" --repo "$REPO" --json apiUrl,isDraft,url)"
api="$(jq -r .apiUrl <<<"$release")"
draft="$(jq -r .isDraft <<<"$release")"

remote="$(mktemp)"
trap 'rm -f "$remote"' EXIT
gh api --paginate "$api/assets?per_page=100" --jq '.[] | [.name, .size, (.digest // "-")] | @tsv' > "$remote"

count=0
for file in "$DIR"/*; do
  name="$(basename "$file")"
  line="$(awk -F'\t' -v name="$name" '$1 == name' "$remote")"
  [ -n "$line" ] || fail "$TAG has no $name"
  size="$(cut -f2 <<<"$line")"
  digest="$(cut -f3 <<<"$line")"
  want_size="$(wc -c < "$file" | tr -d ' ')"
  want="sha256:$(sha256sum "$file" | cut -d' ' -f1)"
  [ "$size" = "$want_size" ] || fail "$TAG: $name is $size bytes, expected $want_size"
  if [ "$digest" = - ]; then
    echo "::warning::$TAG: GitHub reports no digest for $name; checked its size only"
  elif [ "$digest" != "$want" ]; then
    fail "$TAG: $name is $digest, expected $want"
  fi
  count=$((count + 1))
done
[ "$count" -gt 0 ] || fail "$DIR is empty"
total="$(wc -l < "$remote" | tr -d ' ')"
[ "$total" = "$count" ] || fail "$TAG has $total files, expected the $count in $DIR: $(cut -f1 "$remote" | tr '\n' ' ')"
echo "$TAG has the $count files of $DIR, byte for byte"

[ "$PUBLIC" = --public ] || exit 0

[ "$draft" = false ] || fail "$TAG is still a draft"
if [ -n "${EXPECTED_COMMIT:-}" ]; then
  commit="$(gh api "repos/$REPO/commits/$TAG" --jq .sha)"
  [ "$commit" = "$EXPECTED_COMMIT" ] || fail "tag $TAG points at $commit, expected $EXPECTED_COMMIT"
fi
download="https://github.com/$REPO/releases/download/$TAG"
for file in "$DIR"/*; do
  name="$(basename "$file")"
  # The first byte is enough: the content was compared above, by digest.
  curl -fsSL --retry 5 --retry-all-errors --range 0-0 -o /dev/null "$download/$name" ||
    fail "$download/$name does not download"
done
if [ -f "$DIR/SHA256SUMS.txt" ]; then
  curl -fsSL --retry 5 --retry-all-errors "$download/SHA256SUMS.txt" | cmp -s - "$DIR/SHA256SUMS.txt" ||
    fail "the public $download/SHA256SUMS.txt differs from the one built"
fi
echo "$(jq -r .url <<<"$release") is public and serves all $count files"
