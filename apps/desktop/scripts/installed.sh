#!/usr/bin/env bash
# Install a desktop package the way a user does, then smoke-test the installed app (smoke.mjs).
#
#   bash apps/desktop/scripts/installed.sh <package>
#
#   .dmg          macOS: copied to /Applications from the mounted image and checked by Gatekeeper as
#                 a browser download would be. A Developer ID build must be accepted, the disk image
#                 and the app with their notarization tickets stapled. An ad-hoc signed one, which
#                 Gatekeeper always blocks, gets a warning, or fails with REQUIRE_SIGNED=true.
#   .exe / .msi   Windows: silent install (NSIS for the current user, MSI for the machine).
#   .deb / .rpm   Linux: installed with apt or dnf in a clean container (Ubuntu 24.04, Debian 12,
#                 Fedora 42), so a missing dependency is not hidden by what the runner has.
#   .AppImage     Linux: run directly, as downloaded. The runner is a server without a desktop, so
#                 it first gets what every desktop has and an AppImage leaves out on purpose: the
#                 graphics driver libraries (EGL, GL, GBM). Ubuntu 22.04 and later also need
#                 libfuse2, which a user installs once for every AppImage.
#
# Logs go to installed-logs/. Needs Docker for .deb and .rpm, and Node.js for the others.
set -euo pipefail

pkg="$1"
root="$(cd "$(dirname "$0")/../../.." && pwd)"
logs="$root/installed-logs"
mkdir -p "$logs"
cd "$root"
pkg="$(cd "$(dirname "$pkg")" && pwd)/$(basename "$pkg")"
smoke="apps/desktop/scripts/smoke.mjs"

linux_in() { # <image> <install command> <package mounted at /pkg/...>
  local image="$1" install="$2"
  echo "::group::$image"
  docker run --rm -v "$root:/w:ro" -v "$(dirname "$pkg"):/pkg:ro" -w /w -e HOME=/tmp "$image" bash -euo pipefail -c "
    $install
    bin=\$(command -v thingprism-desktop)
    echo \"installed: \$bin\"; ls -l \$(dirname \$bin)/thingprism-*
    dbus-run-session -- xvfb-run -a node $smoke \$bin
  " 2>&1 | tee "$logs/$(echo "$image" | tr ':/' '--').log"
  echo "::endgroup::"
}

case "$pkg" in
  *.dmg)
    # A browser marks downloads as quarantined; files copied out of a quarantined image are too.
    xattr -w com.apple.quarantine "0083;$(printf %x "$(date +%s)");Safari;$(uuidgen)" "$pkg"
    mnt="$(mktemp -d)"
    hdiutil attach -nobrowse -readonly -mountpoint "$mnt" "$pkg" >/dev/null
    rm -rf /Applications/ThingPrism.app
    ditto "$mnt/ThingPrism.app" /Applications/ThingPrism.app
    hdiutil detach "$mnt" >/dev/null
    app=/Applications/ThingPrism.app
    codesign --verify --deep --strict --verbose=2 "$app"
    # The widgets: the system starts them only in a sandbox, and reads what one can choose from their description.
    widgets="$app/Contents/PlugIns/ThingPrismWidgets.appex"
    codesign -d --entitlements - --xml "$widgets" 2>/dev/null | grep -q 'com.apple.security.app-sandbox' \
      || { echo "::error::the widgets are missing or have no sandbox"; exit 1; }
    test -f "$widgets/Contents/Resources/Metadata.appintents/extract.actionsdata"
    codesign --verify --strict "$app/Contents/Frameworks/libthingprism_widgets.dylib"
    accepted=0
    spctl --assess --type execute -vvv "$app" >"$logs/gatekeeper.txt" 2>&1 || accepted=$?
    cat "$logs/gatekeeper.txt"
    signature="$(codesign -dvv "$app" 2>&1)"
    if grep -q '^Authority=Developer ID Application' <<<"$signature"; then
      # Signed for distribution: it must open with a double-click, with the notarization ticket
      # stapled so that this works offline too.
      if [ "$accepted" != 0 ]; then
        echo "::error::Gatekeeper rejects the Developer ID signed ThingPrism.app"
        syspolicy_check distribution "$app" 2>&1 | tee -a "$logs/gatekeeper.txt" || true
        exit 1
      fi
      xcrun stapler validate "$app"
      spctl --assess --type open --context context:primary-signature -vvv "$pkg"
      xcrun stapler validate "$pkg"
    elif [ "${REQUIRE_SIGNED:-false}" = true ]; then
      echo "::error::ThingPrism.app is not signed with a Developer ID, and this build must be (set the Apple secrets, see docs/release-maintenance.md)"
      exit 1
    else
      # Ad-hoc signed (no Apple developer certificate): Gatekeeper blocks a downloaded copy until the
      # user allows it in Privacy & Security, or clears the quarantine flag as the release notes say.
      echo "::warning::ThingPrism.app is not signed with a Developer ID: a downloaded copy opens only after the user allows it"
    fi
    # The rest of the test runs the app as a user who allowed it.
    xattr -dr com.apple.quarantine "$app"
    node "$smoke" "$app/Contents/MacOS/thingprism-desktop"
    exit 0
    ;;
  *.exe)
    powershell -NoProfile -Command "Start-Process -Wait -FilePath '$(cygpath -w "$pkg")' -ArgumentList '/S'"
    dir="$LOCALAPPDATA/ThingPrism"
    ;;
  *.msi)
    powershell -NoProfile -Command "\$p = Start-Process -Wait -PassThru msiexec -ArgumentList '/i','$(cygpath -w "$pkg")','/qn','/l*v','$(cygpath -w "$logs/msi.log")'; exit \$p.ExitCode"
    dir="$PROGRAMFILES/ThingPrism"
    ;;
  *.deb)
    for image in ubuntu:24.04 debian:12; do
      linux_in "$image" "export DEBIAN_FRONTEND=noninteractive; apt-get update -qq
        apt-get install -y -qq /pkg/$(basename "$pkg") xvfb xauth dbus-x11 nodejs >/dev/null"
    done
    exit 0
    ;;
  *.rpm)
    linux_in fedora:42 "dnf install -y -q /pkg/$(basename "$pkg") /usr/bin/xvfb-run xorg-x11-xauth dbus-daemon nodejs >/dev/null"
    exit 0
    ;;
  *.AppImage)
    sudo apt-get update -qq && sudo apt-get install -y -qq libfuse2t64 libegl1 libgl1 libgles2 libgbm1 xvfb dbus-x11 >/dev/null
    chmod +x "$pkg"
    dbus-run-session -- xvfb-run -a node "$smoke" "$pkg"
    exit 0
    ;;
  *)
    echo "unknown package: $pkg" >&2
    exit 2
    ;;
esac

# Windows: the installed app, whatever the installer named its executable.
echo "installed into $dir:"
ls -l "$dir"
exe="$(find "$dir" -maxdepth 1 -iname '*.exe' ! -iname 'uninstall*' ! -iname 'thingprism-server*' | head -1)"
[ -n "$exe" ] || { echo "::error::no app executable in $dir"; exit 1; }
node "$smoke" "$exe"
