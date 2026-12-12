#!/usr/bin/env bash
# Build the iOS app as an unsigned IPA: build/ThingPrism-<version>-ios-unsigned.ipa.
#
# Needs Xcode (Capacitor 8: Xcode 26 or later). The IPA carries no signature. Sign it before
# installing: with a self-signing app on the phone, with AltStore/Sideloadly, or with your own
# Apple certificate. DERIVED_DATA picks Xcode's build folder (default build/ios-derived).
set -euo pipefail
cd "$(dirname "$0")/.."

version=$(node -p "require('./package.json').version")
derived=${DERIVED_DATA:-build/ios-derived}
out="$PWD/build/ThingPrism-$version-ios-unsigned.ipa"

pnpm exec cap sync ios

xcodebuild \
  -project ios/App/App.xcodeproj \
  -scheme App \
  -configuration Release \
  -destination 'generic/platform=iOS' \
  -derivedDataPath "$derived" \
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO CODE_SIGN_IDENTITY= \
  build

app="$derived/Build/Products/Release-iphoneos/App.app"
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
mkdir "$stage/Payload"
cp -R "$app" "$stage/Payload/"
mkdir -p "$(dirname "$out")"
rm -f "$out"
(cd "$stage" && zip -qry "$out" Payload)
echo "$out"
