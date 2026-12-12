# ThingPrism mobile apps (iOS, Android)

A [Capacitor 8](https://capacitorjs.com) shell that connects to a ThingPrism server and shows that
server's web UI. The phone layout (tab bar, iOS-style navigation bar, 我的) lives in the web app
(`apps/web/src/app/phone/`), so the apps and a phone browser get the same pages. The apps keep no
data of their own. Like `apps/desktop`, the shell holds no product logic.

| Path | What lives there |
| --- | --- |
| `www/` | The pages bundled in the app: `index.html` (connect to a server, recent servers), `error.html` (the server cannot be reached), `app.js`, `styles.css` |
| `capacitor.config.json` | App id `com.mqttsnet.thingprism`, any server may be opened (`allowNavigation: ["*"]`, plain HTTP allowed for home networks), the user agent ends in `ThingPrismApp` |
| `ios/`, `android/` | The native projects. Open them with `pnpm exec cap open ios` / `android` |
| `resources/`, `scripts/icons.sh` | Icon and splash sources, and the script that renders them (macOS `sips`) |
| `scripts/build-ios.sh` | Unsigned IPA: `build/ThingPrism-<version>-ios-unsigned.ipa` (needs Xcode 26 or later) |
| `scripts/build-android.sh` | APK: `build/ThingPrism-<version>-android.apk` (needs JDK 21 and the Android SDK) |
| `scripts/android-smoke.sh` | The Mobile workflow's emulator test: connect, open a stand-in server, switch back |

## How it works

1. The app starts on `www/index.html`. With a saved server it goes straight there; otherwise the
   user enters the address they open ThingPrism at in a browser. The page checks it with
   `GET /api/health` through the native HTTP plugin (no CORS needed, so servers since 0.0.4 work
   unchanged), remembers it and opens it.
2. The server's web UI runs in the web view and signs in with its usual cookie. It knows it is in the
   app from the user agent (`ThingPrismApp`), and then offers 切换服务器 on the login page and on
   我的, which go back to the app's own page: `capacitor://localhost/index.html?switch=1` on iOS,
   `https://localhost/index.html?switch=1` on Android.
3. If the server cannot be reached, the app shows `www/error.html` (retry, or change server).

The server must be reachable from the phone. A Docker install listens on `127.0.0.1` only: on a home
network start it with `THINGPRISM_BIND=0.0.0.0`; over the internet put HTTPS in front of it.

## Build

```bash
pnpm install
pnpm --filter @thingprism/mobile ios       # unsigned IPA (macOS with Xcode)
pnpm --filter @thingprism/mobile android   # APK (ANDROID_HOME set)
```

The version comes from `/VERSION` (`make version-sync` writes it into `package.json`, the Xcode
project's `MARKETING_VERSION`/`CURRENT_PROJECT_VERSION` and Gradle's `versionName`/`versionCode`).

The IPA is not signed: sign it before installing, with a self-signing app on the phone, with
AltStore or Sideloadly and an Apple ID, or with your own certificate. The APK is signed with the
keystore in `ANDROID_KEYSTORE_FILE` (with `ANDROID_KEYSTORE_PASSWORD`, `ANDROID_KEY_ALIAS`,
`ANDROID_KEY_PASSWORD`) when it is set, and with the machine's debug key otherwise. Never commit a
keystore: the Release workflow reads it from repository secrets (docs/release-maintenance.md).

## Try it

```bash
pnpm --filter @thingprism/mobile exec cap sync
pnpm --filter @thingprism/mobile exec cap open ios        # run on a simulator from Xcode
```

In the iOS Simulator, `http://127.0.0.1:<port>` reaches a server on the Mac (`make dev` serves the
web UI on 5173). An Android emulator reaches the computer at `10.0.2.2`.

The Mobile workflow (`.github/workflows/mobile.yml`) builds both apps on every pull request that
touches this folder, starts the APK on an Android emulator and keeps both files as artifacts.

## Limits of this first version

- The web UI comes from the server, so the app needs the server to be online, and any page the
  server serves can use the shell's plugins on iOS (saved servers, native HTTP). Only connect to
  servers you trust.
- No push notifications, QR pairing or "share to ThingPrism" yet. Google sign-in is hidden in the
  app because Google refuses sign-in inside embedded web views.
- docs/mobile-apps.md describes the plan beyond this: the interface bundled in the app, device
  tokens, native capture and push.
