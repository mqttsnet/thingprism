#!/usr/bin/env bash
# Build the Android app: build/ThingPrism-<version>-android.apk.
#
# Needs JDK 21 and the Android SDK (ANDROID_HOME; Android Studio installs one, GitHub's Ubuntu runners
# have one). Signed with the keystore in ANDROID_KEYSTORE_FILE when set (see android/app/build.gradle),
# otherwise with this machine's debug key.
set -euo pipefail
cd "$(dirname "$0")/.."

export ANDROID_HOME=${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}
if [[ -z "$ANDROID_HOME" ]]; then
  echo "Set ANDROID_HOME to the Android SDK." >&2
  exit 1
fi

version=$(node -p "require('./package.json').version")
out="$PWD/build/ThingPrism-$version-android.apk"

pnpm exec cap sync android
(cd android && ./gradlew --no-daemon assembleRelease)

mkdir -p build
cp android/app/build/outputs/apk/release/app-release.apk "$out"
echo "$out"
