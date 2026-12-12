#!/usr/bin/env bash
# Regenerate the app icons and launch images of both native projects from resources/*.svg.
# Needs macOS (sips renders the SVGs). The results are committed; CI does not run this.
#
#   bash apps/mobile/scripts/icons.sh
set -euo pipefail
cd "$(dirname "$0")/.."

res=resources
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

render() { # <svg> <png> <size>
  sips -s format png "$1" --out "$work/full.png" >/dev/null
  sips -z "$3" "$3" "$work/full.png" --out "$2" >/dev/null
}

# iOS: one 1024 px icon (Xcode derives the rest). App icons must be opaque: a JPEG round trip
# drops the alpha channel.
ios=ios/App/App/Assets.xcassets
render "$res/icon.svg" "$work/icon.png" 1024
sips -s format jpeg -s formatOptions 100 "$work/icon.png" --out "$work/icon.jpg" >/dev/null
sips -s format png "$work/icon.jpg" --out "$ios/AppIcon.appiconset/AppIcon-512@2x.png" >/dev/null

# iOS launch screen: the logo in the middle of the page colour (the storyboard fills the screen
# with this square image, so only its middle shows).
render "$res/splash-logo.svg" "$work/logo.png" 360
sips -p 2732 2732 --padColor F6F6F6 "$work/logo.png" --out "$work/splash.png" >/dev/null
for name in splash-2732x2732.png splash-2732x2732-1.png splash-2732x2732-2.png; do
  cp "$work/splash.png" "$ios/Splash.imageset/$name"
done

# Android launcher icons: legacy square and round icons, and the adaptive icon's foreground.
android=android/app/src/main/res
for density in mdpi:48 hdpi:72 xhdpi:96 xxhdpi:144 xxxhdpi:192; do
  dir="$android/mipmap-${density%%:*}"
  size="${density##*:}"
  render "$res/icon-legacy.svg" "$dir/ic_launcher.png" "$size"
  render "$res/icon-round.svg" "$dir/ic_launcher_round.png" "$size"
  render "$res/icon-foreground.svg" "$dir/ic_launcher_foreground.png" $((size * 108 / 48))
done

# Android launch screen (before Android 12): drawable/splash.xml centres this logo.
mkdir -p "$android/drawable-nodpi"
render "$res/splash-logo.svg" "$android/drawable-nodpi/splash_logo.png" 384

echo "icons and launch images written"
