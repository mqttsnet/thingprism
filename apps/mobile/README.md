# ThingPrism mobile apps (iOS, Android)

A [Capacitor 8](https://capacitorjs.com) shell that connects to a ThingPrism server and shows the
phone app that server serves at `/m/` (`apps/phone`: Ionic Vue in iOS mode, the same on both
platforms). The Docker image and the desktop app are the servers; the apps keep no data of their
own and run no product logic. Like `apps/desktop`, the shell holds no product logic: its own pages
only pick a server, and its native code only routes pairing links to them.

| Path | What lives there |
| --- | --- |
| `www/` | The pages bundled in the app: `index.html` (scan to connect, recent servers, add a server), `error.html` (the server cannot be reached), `app.js`, `styles.css` |
| `capacitor.config.json` | App id `com.mqttsnet.thingprism`, any server may be opened (`allowNavigation: ["*"]`, plain HTTP allowed for home networks), the user agent ends in `ThingPrismApp` |
| `ios/`, `android/` | The native projects. Open them with `pnpm exec cap open ios` / `android` |
| `resources/`, `scripts/icons.sh` | Icon and splash sources, and the script that renders them (macOS `sips`) |
| `scripts/build-ios.sh` | Unsigned IPA: `build/ThingPrism-<version>-ios-unsigned.ipa` (needs Xcode 26 or later) |
| `scripts/build-android.sh` | APK: `build/ThingPrism-<version>-android.apk` (needs JDK 21 and the Android SDK) |
| `scripts/android-smoke.sh` | The Mobile workflow's emulator test: connect, open a stand-in server, switch back, open a pairing link |

## How it works

1. The app starts on `www/index.html`. With a saved server it goes straight there. Otherwise the
   user connects one of two ways:
   - **Scan to connect** (扫码连接): on a computer, 设置 → 个人 → 手机 App shows a QR code with a
     pairing link, `thingprism://pair?server=<address>&code=<code>`. The app scans it with
     `@capacitor/barcode-scanner`; the system camera opens the app with it too, and it can be
     pasted into the address field.
   - **Address and password**: the address the server is reached at (a domain, a LAN address,
     a Tailscale address); the user signs in on the server's sign-in page.
2. The page checks the server with `GET /api/health` through the native HTTP plugin (no CORS
   needed), remembers it and opens `<server>/m/`, or `<server>/m/pair?code=<code>` for a pairing
   link. That page exchanges the code (`POST /api/auth/pair`) for an ordinary login session with
   a cookie, as a browser has. The code works once, for ten minutes; the phone is then listed
   under 账号安全 → 登录设备 as 手机 App and can be signed out there.
3. The phone app knows it is in the app from the user agent (`ThingPrismApp`) and offers 切换服务器
   on its sign-in page and in 我的, which go back to the app's own page:
   `capacitor://localhost/index.html?switch=1` on iOS, `https://localhost/index.html?switch=1` on
   Android.
4. Pairing links that arrive while the app runs (the user scanned the QR code with the system
   camera) are routed by `MainActivity.java` (Android) and `SceneDelegate.swift` (iOS) to
   `index.html?link=<link>`; a link that started the app is read with `App.getLaunchUrl`.
5. If the server cannot be reached, the app shows `www/error.html` (retry, or change server).

## What the phone app does

Routine operations only, laid out like an iOS app (large titles, inset grouped lists, one primary
action per screen, sheets for secondary steps, light and dark):

- **工作台**: what needs you (posts to handle, accounts to sign in again, AI steps waiting for
  approval), today's queue, announcements, notifications.
- **作品**: search and read works, write a new one, edit the title and text, add photos from the
  camera or the album.
- **发布**: publish a work to the accounts granted to you (pick or make its platform versions,
  semi-automatic or automatic, now or later, confirm the compliance reminders); the job list and
  details, retry, cancel, change the time, 待人工确认, and the remote browser to finish a post.
- **账号**: the accounts granted to you, check their login, sign in through the remote browser
  (for a QR code sign-in, take a screenshot and pick it in the platform app's scanner), pause and
  resume.
- **我的**: profile, password, two-step sign-in, devices, pairing, notification preferences,
  language, appearance, workspace, server, sign out, and 电脑版页面 for the rest.

Everything else (members, workspace and system settings, models, search, mail, channels, proxies,
runners, batch account changes, audit and security logs, MCP tokens, AI schedules, the calendar,
the library, platform administration, diagnostics, import and backup) is on the computer.

## Which address a phone uses

- **Desktop app**: a super admin turns on 允许手机连接 (设置 → 个人 → 手机 App). The server then
  also listens on every network of the computer at a port (8736 unless changed), and the page lists
  its LAN and Tailscale addresses for the QR code.
- **Docker**: the container's port mapping or a domain. On a home network start it with
  `THINGPRISM_BIND=0.0.0.0`; from outside, put Nginx with HTTPS in front and set
  `THINGPRISM_PUBLIC_URL`, `THINGPRISM_COOKIE_SECURE=true` and `THINGPRISM_FORWARDED_ALLOW_IPS`.
- **Tailscale** on the server machine and the phone reaches it from anywhere without opening a
  port; `tailscale serve --bg 8736` gives it an HTTPS name.

A LAN or Tailscale `http://` address is not encrypted by ThingPrism itself (Tailscale encrypts its
tunnel). Never forward the desktop app's or the container's port to the internet. Copy-paste
examples for Nginx and Tailscale: [docs/deployment.md](../../docs/deployment.md) (Chinese).

## Build

```bash
pnpm install
pnpm --filter @thingprism/mobile ios       # unsigned IPA (macOS with Xcode)
pnpm --filter @thingprism/mobile android   # APK (ANDROID_HOME set)
```

The version comes from `/VERSION` (`make version-sync` writes it into `package.json`, the Xcode
project's `MARKETING_VERSION`/`CURRENT_PROJECT_VERSION` and Gradle's `versionName`/`versionCode`).
Both scripts run `cap sync`, which writes the plugin lists (`ios/App/CapApp-SPM/Package.swift`,
`android/capacitor.settings.gradle`, `android/app/capacitor.build.gradle`).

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

In the iOS Simulator, `http://127.0.0.1:<port>` reaches a server on the Mac. The phone app is
built into the web app's `dist/m/`, so serve a build (`make image && make up`, or
`pnpm --filter '@thingprism/phone...' build` and `THINGPRISM_WEB_DIST=apps/web/dist`); for work on
the phone app itself, `pnpm --filter @thingprism/phone dev` serves it at
`http://127.0.0.1:5174/m/` with `/api` proxied to `THINGPRISM_API_URL` (default
`http://127.0.0.1:8736`). An Android emulator reaches the computer at `10.0.2.2`. A pairing link
can be sent to a running emulator with
`adb shell "am start -a android.intent.action.VIEW -d 'thingprism://pair?server=…&code=…'"`.

The Mobile workflow (`.github/workflows/mobile.yml`) builds both apps on every pull request that
touches this folder, starts the APK on an Android emulator and keeps both files as artifacts.

## Limits

- The UI comes from the server, so the app needs the server to be online, and any page the server
  serves can use the shell's plugins on iOS (saved servers, native HTTP, the scanner). Only connect
  to servers you trust.
- Signing in uses the web cookie of a normal login session, not a device token; clearing the app's
  data signs it out.
- Android 8.0 or later (the scanner needs it). iOS asks for local network access the first time a
  LAN address is opened, and for the camera the first time 扫码连接 is used.
- No push notifications or "share to ThingPrism" yet, and no app-store release: the web-view shell
  does not meet App Store guideline 4.2. Google sign-in is hidden in the app because Google refuses
  sign-in inside embedded web views.
