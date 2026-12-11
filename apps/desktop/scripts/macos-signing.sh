#!/usr/bin/env bash
# Developer ID signing and notarization of the macOS app on a CI runner. The Desktop workflow runs
# it when the repository has the Apple secrets (docs/release-maintenance.md, 桌面端 → macOS 签名);
# without them the app keeps its ad-hoc signature.
#
#   macos-signing.sh import             import the certificate into a keychain of its own, and
#                                       export APPLE_SIGNING_IDENTITY to the following steps. Tauri
#                                       then signs the app with it, notarizes the app and staples
#                                       the ticket (APPLE_ID, APPLE_PASSWORD, APPLE_TEAM_ID).
#   macos-signing.sh notarize <dmg>     sign the disk image, notarize it and staple the ticket, so
#                                       that the download itself passes Gatekeeper, offline too.
#   macos-signing.sh cleanup            delete that keychain.
#
# import reads APPLE_CERTIFICATE (the "Developer ID Application" certificate and its private key,
# exported from Keychain Access as .p12, base64-encoded) and APPLE_CERTIFICATE_PASSWORD. notarize
# reads APPLE_SIGNING_IDENTITY, APPLE_ID, APPLE_PASSWORD (an app-specific password) and APPLE_TEAM_ID.
set -euo pipefail

keychain="${RUNNER_TEMP:-${TMPDIR:-/tmp}}/thingprism-signing.keychain-db"

export_env() { # <name> <value>: for the following steps of the job, or this shell when run by hand
  if [ -n "${GITHUB_ENV:-}" ]; then echo "$1=$2" >>"$GITHUB_ENV"; else echo "export $1='$2'"; fi
}

case "${1:-}" in
  import)
    : "${APPLE_CERTIFICATE:?}" "${APPLE_CERTIFICATE_PASSWORD:?}"
    work="$(mktemp -d)"
    trap 'rm -rf "$work"' EXIT
    base64 --decode <<<"$APPLE_CERTIFICATE" >"$work/certificate.p12"
    password="$(openssl rand -hex 24)"
    security delete-keychain "$keychain" 2>/dev/null || true
    security create-keychain -p "$password" "$keychain"
    # No auto-lock during the build, and codesign may use the key without asking.
    security set-keychain-settings -lut 21600 "$keychain"
    security unlock-keychain -p "$password" "$keychain"
    security import "$work/certificate.p12" -k "$keychain" -f pkcs12 -P "$APPLE_CERTIFICATE_PASSWORD" \
      -T /usr/bin/codesign -T /usr/bin/security
    security set-key-partition-list -S apple-tool:,apple:,codesign: -s -k "$password" "$keychain" >/dev/null
    # A .p12 from Keychain Access holds only the certificate; the chain needs Apple's intermediate.
    curl -fsSL --retry 3 -o "$work/DeveloperIDG2CA.cer" https://www.apple.com/certificateauthority/DeveloperIDG2CA.cer
    security import "$work/DeveloperIDG2CA.cer" -k "$keychain" >/dev/null 2>&1 || true
    # Search this keychain first, then the ones the runner already has.
    existing=()
    while read -r line; do existing+=("$(sed -e 's/^ *"//' -e 's/"$//' <<<"$line")"); done < <(security list-keychains -d user)
    security list-keychains -d user -s "$keychain" ${existing[@]+"${existing[@]}"}
    identities="$(security find-identity -v -p codesigning "$keychain")"
    identity="$(awk -F'"' '/"Developer ID Application: / { print $2; exit }' <<<"$identities")"
    if [ -z "$identity" ]; then
      echo "$identities"
      echo "::error::APPLE_CERTIFICATE holds no valid \"Developer ID Application\" identity. Export that certificate together with its private key (.p12) from Keychain Access."
      exit 1
    fi
    echo "Signing as: $identity"
    export_env APPLE_SIGNING_IDENTITY "$identity"
    ;;

  notarize)
    dmg="${2:?usage: macos-signing.sh notarize <dmg>}"
    : "${APPLE_SIGNING_IDENTITY:?}" "${APPLE_ID:?}" "${APPLE_PASSWORD:?}" "${APPLE_TEAM_ID:?}"
    codesign --force --sign "$APPLE_SIGNING_IDENTITY" --timestamp "$dmg"
    result="$(xcrun notarytool submit "$dmg" --apple-id "$APPLE_ID" --password "$APPLE_PASSWORD" \
      --team-id "$APPLE_TEAM_ID" --wait --timeout 45m --output-format json)" || true
    echo "$result"
    status="$(node -e 'try { console.log(JSON.parse(process.argv[1]).status || "") } catch { console.log("") }' "$result")"
    if [ "$status" != Accepted ]; then
      id="$(node -e 'try { console.log(JSON.parse(process.argv[1]).id || "") } catch { console.log("") }' "$result")"
      if [ -n "$id" ]; then
        xcrun notarytool log "$id" --apple-id "$APPLE_ID" --password "$APPLE_PASSWORD" --team-id "$APPLE_TEAM_ID" || true
      fi
      echo "::error::Apple did not notarize $(basename "$dmg") (status: ${status:-none})"
      exit 1
    fi
    xcrun stapler staple "$dmg"
    xcrun stapler validate "$dmg"
    spctl --assess --type open --context context:primary-signature -vvv "$dmg"
    ;;

  cleanup)
    security delete-keychain "$keychain" 2>/dev/null || true
    ;;

  *)
    echo "usage: macos-signing.sh import | notarize <dmg> | cleanup" >&2
    exit 2
    ;;
esac
