#!/usr/bin/env bash
# Install an older desktop build the way a user does, then update it to a new one from inside the
# app, and check that the new version runs on the same data (update-smoke.mjs).
#
#   bash apps/desktop/scripts/updated.sh <older.AppImage> <new.AppImage>
#
# Linux AppImage only: deb and rpm are updated by the package manager. The older build is this
# commit's app built as version 0.0.0, trusting the same update key as the new build and looking for
# updates at http://127.0.0.1:18790/ (desktop.yml). The new AppImage needs its signature next to it
# (<new.AppImage>.sig). The runner gets what every desktop has first, as in installed.sh. The
# AppImage is installed into ~/Applications, where users keep AppImages and the app can replace
# itself. Logs go to installed-logs/. Needs Node.js.
set -euo pipefail

older="$1"
new="$2"
root="$(cd "$(dirname "$0")/../../.." && pwd)"
logs="$root/installed-logs"
mkdir -p "$logs"
cd "$root"
version="$(cat VERSION)"
[ -f "$new.sig" ] || { echo "::error::$new has no signature ($new.sig)"; exit 1; }

sudo apt-get update -qq && sudo apt-get install -y -qq libfuse2t64 libegl1 libgl1 libgles2 libgbm1 xvfb dbus-x11 >/dev/null
installed="$HOME/Applications/ThingPrism.AppImage"
mkdir -p "$(dirname "$installed")"
cp "$older" "$installed"
chmod +x "$installed"
chmod +x "$new"

# The shell's own record of the update steps (update.rs), kept whatever happens.
trap 'cp -f "$HOME/.local/share/com.mqttsnet.thingprism/logs/update.log" "$logs/update-shell.log" 2>/dev/null || true' EXIT
dbus-run-session -- xvfb-run -a node apps/desktop/scripts/update-smoke.mjs "$installed" "$new" "$version" 2>&1 |
  tee "$logs/update.log"
