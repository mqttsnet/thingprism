# ThingPrism Desktop

The desktop app packages the ThingPrism server and web UI for macOS, Windows and Linux. It works the same way as personal mode in Docker, with SQLite and the data kept in the OS app-data folder.

Installers for every release are on the [GitHub releases page](https://github.com/mqttsnet/thingprism/releases/latest), with a `SHA256SUMS.txt`.

> [!IMPORTANT]
> macOS builds are signed with a Developer ID and notarized when the repository has the Apple secrets (`APPLE_CERTIFICATE`, `APPLE_CERTIFICATE_PASSWORD`, `APPLE_ID`, `APPLE_PASSWORD`, `APPLE_TEAM_ID`; setup in [docs/release-maintenance.md](../../docs/release-maintenance.md)), through `scripts/macos-signing.sh`. Without them a build has an ad-hoc signature only and Gatekeeper blocks a downloaded copy: after the first attempt to open it, choose **Open Anyway** under **System Settings → Privacy & Security**, or run `xattr -dr com.apple.quarantine /Applications/ThingPrism.app` once. The Release workflow refuses to publish such a build unless it is run with **unsigned-macos** ticked. Windows builds are not signed and show a SmartScreen prompt. Installed apps update themselves from the update dialog, except `.deb` and `.rpm` (see [Updates](#updates)).

## How it works

```
ThingPrism (Tauri 2 shell)                     thingprism-server (sidecar)
  ├─ splash page while the server starts ───►  thingprism all --port <free port> --exit-on-stdin-close
  ├─ waits for GET /api/health                 ├─ data:  <app data>/thingprism.db, setup-token, backups/
  ├─ opens http://127.0.0.1:<port>/            └─ serves the same API and web UI as the Docker image
  └─ holds the server's stdin
```

- The shell contains no product logic. Everything the user sees is the same web UI as the Docker deployment.
- On the first start nobody is asked for anything: the shell lets its window in through a private line to the server (`src-tauri/src/line.rs`, `server/src/thingprism/modules/workspace/shell_api.py`), which makes the owner of this computer, and the welcome page offers the tools that are signed in here already. The owner has no password until they choose one, which moving or exporting accounts and backups ask for. The app goes on opening by itself then, unless the owner turns on 打开应用时要登录 in Settings; with several people it asks for the sign-in like every browser. Installations that were set up with a password keep it.
- The server stops by itself when its standard input closes. This happens whenever the shell exits, including when it crashes or is killed, so no server is left holding the database.
- Only one instance runs at a time. Opening the app again shows the window of the one that runs.
- **AppImage** (`appimage.rs`): the image is there only while the app runs, so the server is copied out of it once per download (about 95 MB in `~/.local/share/com.mqttsnet.thingprism/servers/`, older copies are removed) and runs from there. Open windows, their relays and terminals go on when the app is closed, as with the other packages; and it starts on newer kernels, where the server refuses to run from the image. Variables that point into the image are not handed on to browsers and tools.
- **Port** (`port.rs`): the first start looks for a free one from 18736 on, and `desktop.json` keeps it. Other apps are given the gateway's address, and to the web view another port is another site, where nothing is remembered. It changes only when another program has it. `THINGPRISM_DESKTOP_PORT` overrides it and is not kept, as tests do; so a test that sets it does not see this.
- **Window** (`window.rs`): size and place are kept for the next start, and a screen that is gone does not count. The window is made in the colours of the interface and shown once there is something in it, so it never flashes white; the page says when it is dark or light by choice (`window_look`). On macOS there is a menu at the top of the screen (`menu.rs`) in the language of the interface; 放大 and 缩小 there change the page's own text size (设置 → 外观), so that official pages stay in their place. `src-tauri/Info.plist` names the languages, or macOS shows its own part of the menus and dialogs in English.
- **Lock when nobody is there** (`lock.rs`, 设置 → 隐私 → 离开时锁定, off by default): after five minutes without a touch on this computer the page covers itself, official pages and their windows are hidden, and the menus name no account, until the system confirms that its owner is back (`identity/`). Quitting and opening the app again does not open it. Where the system cannot say who sits there, the setting is left out. It guards an open screen, not the files on the disk.
- **When the server does not start**, the page shown while it starts (`splash/`) says so, with the last lines of the log, and offers to try again, to open the log and to quit.
- **Tray** (`src-tauri/src/tray.rs`; the menu bar on macOS): closing the window leaves the app running there, which can be changed in Settings → General, and the first time a message says so. The shell knows nothing about accounts: the page says what stands in the menu (`tray_fill`), in the language of the interface, and hears which row was clicked (the `thingprism:tray` event). The page lives on while the window is hidden, so what the menu shows is there at once when it opens. Quitting asks first when the page has said that something would be interrupted.
  - Linux: the icon needs a desktop that shows tray icons (GNOME only with an extension) and `libayatana-appindicator3`, on which the packages depend. Without either there is no tray, the setting is left out, and the app ends with its window.
  - macOS shows the icon only for an app bundle, not for the bare program in `target/`. The menu opens for the mouse; VoiceOver cannot open it.
  - Where there is a glance (macOS and Windows, below), the left button opens that and the right one the menu. While it has nothing to show, as before somebody has signed in and while the app is locked, the left button does what it did before: the menu on macOS, the window on Windows. A double click on Windows opens the window in any case.
- **A hidden window goes on working** (`awake.rs`, macOS): the page of the main window keeps the tray right while nobody sees it. `backgroundThrottling` keeps WebKit from suspending it, but WebKit still gives the processes of a hidden page the lowest priority there is, for the processor and for the disk. In the first three hidden starts of a trial on a busy Mac that was short of memory the page stood still, once measured for 44 seconds, and then went on; 27 later starts without the remedy had no gap longer than 3.7 seconds. So the shell always has a script waiting in the page, for which WebKit keeps both processes at the priority of a visible page (47 and 37 instead of 4, in 20 of 20 hidden starts, through the login item of the system, `open` and directly). The page does not get more to do by that: it knows that it is hidden.
- **A page that is not drawn comes back** (`drawn.rs`, macOS): WebKit draws for all pages in one process. When that one hangs, as on a very busy Mac, WebKit gives it up after 15 seconds. As long as the hung process has not really ended, pages that were open stay as they are, or empty, although they go on working and get their animation frames. Loading such a page again, hiding it or another size did not help in a test window; a new process for the page did. So when the drawing process has changed, every page is asked, as soon as it is in sight, to draw a dot nobody sees and to read it back. When three dots in a row are missing, the process of that page is ended and the page is loaded again, at most once a minute. What was typed in and not sent is lost then. Tried on macOS 27.3 with a trial app whose drawing process was stopped (`kill -STOP`): without this the main page and an official page stood still until the end of the trial, with it both moved again about 5 seconds after WebKit had given up. A drawing process that crashes, or is slow for 10 seconds and goes on, needs nothing of this, and nothing happened. The splash is not looked after; the windows of the board are, but that was not tried.
- **The board and the glance** (`src-tauri/src/board/`): cards that float on the desktop, and what is left under the icon while the pointer rests on it. The page of the main window hands over what they show (`board_fill`), and a small page of the server, `/board.html`, draws it, once in each of two windows. The shell reads of it only what it needs itself: whether the board is on, how it looks and behaves, the number by the icon, and whether the state of an account has changed.
  - macOS: panels that never take the keyboard, the Dock or the front, on every desktop, beside a full-screen app only when wanted. Only an `NSPanel` can be clicked without bringing the app to the front, so the page's view is moved into one of ours (`macos.rs`). The glass is the system's, one view under each card: `NSGlassEffectView` from macOS 26 on, `NSVisualEffectView` before (`glass.rs`); the page then draws none. The window ends close around the cards, so a click beside them reaches what lies there. While the glance is kept open by a click it has the keyboard, as a menu has: Escape closes it.
  - The system moves the board with the pointer. Let go, it goes on with the speed it had and comes to rest inside of what is seen of a screen (`glide.rs`, `geometry.rs`), 14 points from the edges; an edge draws it from 70 points. Its place is kept for every arrangement of screens, as its distance from the nearest corner, so it stays there when it grows or the resolution changes.
  - By the icon stand the percentage (orange when little is left) or a ring, on macOS only.
  - Windows and Linux (`plain.rs`): windows without a frame, a place in the taskbar and the keyboard, with nearly solid cards. The glance is there on Windows; on Linux the icon says nothing about the pointer. With Wayland there is no board: no program may say there where its window lies. `board_state` says what a system can do, and the settings leave out the rest.
  - The same facts go into the file of the [widgets](#how-it-works) below (`widgets.rs`). A build without them writes none.
  - While the app is locked there is no board, no glance and no number, and the file for the widgets has no names in it. The same holds before somebody has signed in and ten seconds after the page of the main window is gone; after a minute without it the file for the widgets goes too.
  - Tried on macOS 27.3 with one screen of 60 Hz at 1x, with invented accounts and a pretended pointer: glass, light and dark, pill and cards, throws, hovering, clicks, the lock. Not tried there: a real pointer with the system's own drag, a full-screen app, a second desktop. Only worked out, in tests with a list of screens and a clock: two screens beside and above each other, one that is unplugged, 2x and mixed pixels, 120 Hz. Only compiled: Windows and Linux. Macs before macOS 26 were not at hand; their glass was looked at on this one.
- **Start with the system** (`autostart.rs`): off by default. The system starts the app with `--hidden`, without a window and, on macOS, without a place in the Dock.
- **Is it you** (`identity/`): before a one-time code is shown the page can ask the system to confirm its owner: Touch ID or the account's password on macOS, Windows Hello, and polkit with the user's own password on Linux. polkit knows the question from `linux/com.mqttsnet.thingprism.policy`, which the `.deb` and `.rpm` install; an AppImage installs nothing, so there the setting is left out.
- **Official pages** (`views/`): the page 对话 (Chat) shows the site of an account in a view of its own over a part of our window. The site is a stranger there. The view is made with the web view library (`wry`) and not with Tauri, so nothing of ours is in the page: no objects, no message channel, no scripts. It has a data store of its own per account, leaves through its own relay or not at all, stays on the hosts its site needs, and everything else opens in the system's browser. Our page names a view by its ID only; address, relay and password come over a private line to the server (`line.rs`, a secret made up at every start).
  - A proxy does not hold everything WebKit does. Measured on macOS 27.3: WebRTC sent UDP beside it, and this computer and its network were reached directly. So WebRTC is switched off for pages with a proxy, and a WebKit block list closes the own network to every official page. Before a page with a proxy is loaded, the still empty view is asked whether WebRTC is gone; if it is not, or does not answer, nothing is loaded. With that, no packet and no request went beside the proxy on macOS 27.3 and on Debian 12 (WebKitGTK 2.50.6, which is built without WebRTC anyway).
  - On Windows this has not been measured, so there an account with a proxy is not opened in our window (`HOLDS_THE_PROXY`); it gets the browser window.
  - macOS needs version 14; before that the page opens in the installed browser. The switch for WebRTC on macOS is not public. Language and time zone: Windows takes both per view, macOS and Linux take neither.
  - A page that was closed or whose proxy refuses shows nothing: after 20 seconds without a sign of the site our page is told so.
- **Links** (`links.rs`): `thingprism://join?…` brings the window up and opens the page that asks whether to connect this computer to that server; the link is handed on as untrusted text, `thingprism://open?page=…&account=…` opens a page or an account, as a click on a widget does; `thingprism://add?…#key=…` offers an API key (see [docs/add-link.md](../../docs/add-link.md)), which the page takes with `link_take` and which is never part of an address; any other link only shows the window. The page changes without reloading (the `thingprism:open` event). The system knows the scheme once the app is installed: from `/Applications` on macOS, through the installers on Windows, the `.deb` and `.rpm` on Linux; an AppImage does not register it.
- **Widgets of macOS** (`widgets/`, macOS 14 and later; the app itself starts on macOS 11, without them): what is left of an account, several accounts, the tokens of today, the next reset, a pool and the work windows, for Notification Center and the desktop. It is a WidgetKit extension in `Contents/PlugIns`, written in SwiftUI. It asks nobody for anything: the page works the facts out for the board (`apps/web/src/features/board/content.ts`), the shell writes them to `board.json` in the app's data folder, and the widgets read that one file.
  - The system runs an extension only in a sandbox, whose entitlement (`widgets/Entitlements.plist`) opens this one file for reading. Measured on macOS 27.3 with ad-hoc signatures: the file is read without a question to the user, also after an update with another signature; the file beside it, the list of the folder and writing are refused. A shared container would need a certificate, and writing into the extension's own makes macOS ask.
  - Telling the system to look again needs Swift, and WidgetKit listens to the app's own program only: from a second one in the bundle it answers with an error. So the shell loads `Contents/Frameworks/libthingprism_widgets.dylib` and calls `thingprism_widgets_reload` (`widgets/Reload/`). It works for an app that is only in the menu bar.
  - A widget is not live, the board is. Apple allows one that is looked at about 40 to 70 looks at its data in a day, and does not count those while the app is in front. So the shell asks at once when an account became low, used up or usable again and when the app is locked or unlocked, for mere numbers at most every 15 minutes, and the widgets look by themselves every 30. Countdowns are texts of the system that run by themselves, and what changes at a known time is drawn ahead. When the app has given no sign for 45 minutes, the widgets say from when their figures are; so the shell writes the file every 15 minutes while it runs, also when nothing changed.
  - While the app is locked the file names nobody, and when nobody is signed in there is none: the widgets then show the vendor's name, or one line that says what to do. The gallery shows made-up figures, never one's own.
  - A click opens `thingprism://open?page=…` in the app. The logos are the files of the web app, made into a catalog at build time.
- What the shell keeps for itself (whether it stays in the tray, the language of the menu) is in `desktop.json` in the data folder.
- A server that ends with exit code 86 is started again on the same port: it asks for that to put a backup back before it opens the database. Asking twice within ten seconds ends it.
- The pages served by the sidecar get only these Tauri permissions, and only in the main window and from `http://127.0.0.1:<port>`: send, take back and ask about system notifications, open the system's settings for them, ask how long nobody has touched the computer (the commands `notice_*` and `idle_seconds` of `src-tauri/src/notices/`), set the badge on the Dock or taskbar icon, choose a folder in the system's dialog, the commands for the tray, starting with the system, the identity check, the lock and the official pages described above, filling the board, and the four update commands of [Updates](#updates) (their permissions come from the list in `src-tauri/src/commands.rs`). Nothing else: no shell, no files. The two windows of the board may only ask what to show, say how large they are, begin a drag and name what was clicked, a word out of a short list; their page cannot leave `/board.html`, and has none of the cookies. The capabilities are added at run time in `src-tauri/src/grants.rs`, because the port is only known then.
- The shell does two things a browser does by itself and a web view does not. Links that open a new window (`target="_blank"`, `window.open`) open in the default browser, `mailto:` links in the mail app, and links to the app's own pages stay in its window. Downloads (exports, the diagnostics bundle, recovery codes) are saved to the Downloads folder, with ` (1)` and so on when the name is taken, and the page says where each one went. See `src-tauri/src/window.rs`; the [WebView test](#webview-test) clicks through all of this on Linux. Do not add tauri-plugin-shell or tauri-plugin-opener: their page script takes over `target="_blank"` links and opens them with a command the page may not call, so the links do nothing (0.0.7). The shell starts the sidecar with `std::process`.
- System notifications use each system's current API (`src-tauri/src/notices/`): `UNUserNotificationCenter` on macOS, toasts on Windows, `org.freedesktop.Notifications` on Linux. The page decides what is shown; a click brings the window to the front and the page goes to what it is about, on macOS also when the click started the app. Banner style, sound and Focus are set in the system: on macOS in System Settings → Notifications → ThingPrism.
- macOS asks the user once, when the first notification is due. A build with an ad-hoc signature may send notifications, and what the user has allowed survives an update (tried with macOS 27.3). macOS refuses them, without asking anybody, for an app without any signature and for one that runs from a temporary folder, which is where it puts a downloaded app that was never moved to Applications. The settings page says so.
- On macOS the app runs with the hardened runtime. `src-tauri/Entitlements.plist` disables library validation, because the server in `Resources/server` loads `libpython` and extension modules that are signed separately. Keep this entitlement: the Developer ID signed app needs it just the same.

- **What it takes**, measured on a Mac mini (Apple silicon, macOS 27.3) in December 2026 with an unoptimised shell and the packaged server: the window with something in it after 0.6 s, the first page with its data after 2.7 s (3.1 to 5.8 s for the very first start). At rest the shell and its web view use 0.6 % of one processor with the window open and 0.3 % in the tray, and about 330 to 380 MB of memory, most of it for drawing the page; the server about 180 MB (measured on Linux). Each open window that has a relay or a terminal of ours adds a helper of 37 or 31 MB. After a minute in which every process of the app stood still, as in sleep, the page went on by itself. The board adds about 40 MB and 0.2 % of one processor at rest, 0.8 % while new numbers come every five seconds; the glance about 30 MB more, which it gives back five minutes after it was last seen. It is there 0.3 s after the pointer came to the icon, the first time after half a second (January 2027, the same Mac).

| | macOS | Windows | Linux |
|---|---|---|---|
| Data | `~/Library/Application Support/com.mqttsnet.thingprism` | `%APPDATA%\com.mqttsnet.thingprism` | `~/.local/share/com.mqttsnet.thingprism` |
| Server log | `~/Library/Logs/com.mqttsnet.thingprism/server.log` | `%LOCALAPPDATA%\com.mqttsnet.thingprism\logs\server.log` | `~/.local/share/com.mqttsnet.thingprism/logs/server.log` |
| Update log | `~/Library/Logs/com.mqttsnet.thingprism/update.log` | `%LOCALAPPDATA%\com.mqttsnet.thingprism\logs\update.log` | `~/.local/share/com.mqttsnet.thingprism/logs/update.log` |
| Packages | `.dmg` (Apple silicon, Intel) | NSIS `-setup.exe`, `.msi` (x64) | `.deb`, `.rpm`, `.AppImage` (x64, arm64) |

## Updates

The update dialog of the web UI (`apps/web/src/app/updates/`) asks the shell whether it can update itself, through the commands `update_state`, `update_check`, `update_download` and `update_install` (`src-tauri/src/update.rs`, on [tauri-plugin-updater](https://v2.tauri.app/plugin/updater/)). When it can, the dialog offers **Update now**: the shell downloads the update in the background and checks its signature, and after the user chooses **Install and restart** it stops the server (closing its stdin, so that it releases the data folder), installs the update and starts the new version on the same data. If anything fails, the current version keeps running and the dialog offers the installers instead.

- Supported: the macOS app in a writable folder (not run from the disk image or translocated), the Windows NSIS and MSI installs, and the Linux AppImage. `.deb` and `.rpm` installs are left to the package manager.
- The app trusts one update key, `plugins.updater.pubkey` in `src-tauri/tauri.conf.json`. Only bundles signed with the matching private key, kept in the repository's Actions secrets, are installed. A build with an empty key never updates itself. Setting up the key: [docs/release-maintenance.md](../../docs/release-maintenance.md).
- The app reads `latest-<os>-<arch>-<installer>.json`, then `latest.json`, from the latest GitHub release (`plugins.updater.endpoints`). Installed apps keep these addresses: never change them.
- `ThingPrism --update` checks, downloads and installs without asking, also when the app is already running. Each step is written to `update.log`.

### Update test

```bash
bash apps/desktop/scripts/updated.sh <older.AppImage> <new.AppImage>
```

This installs an older AppImage into `~/Applications`, completes first-run setup, updates it with `--update` to the new one (which needs its `.sig` next to it), and checks that the server stopped before the install, that the AppImage was replaced, and that the new version started on the same data. The older build is the same commit built as version 0.0.0, looking for updates at `http://127.0.0.1:18790/`, where `scripts/update-smoke.mjs` serves the update manifest. The Installers workflow runs it after every desktop build.

## Build

Requirements: Node.js 22 or 24 with corepack, [uv](https://docs.astral.sh/uv/) 0.13+, Rust stable, and the [Tauri prerequisites](https://tauri.app/start/prerequisites/) for your system. On macOS also Xcode 16 or later, not only its command line tools: it builds the widgets.

```bash
pnpm install
pnpm --filter @thingprism/desktop build
```

This runs two steps:

1. `scripts/build-sidecar.mjs` builds the web UI, installs the server into `apps/desktop/.build/venv` with the `desktop` dependency group, and freezes both into one folder with PyInstaller (`sidecar/thingprism-server.spec`), which the app carries as a resource. The result is written to `src-tauri/binaries/server/`. A folder and not one file, because relays and terminals (`relay`, `screen`) are the same program and keep running when the app is closed: one file unpacks itself into a folder that is deleted when the server ends, under the helpers it started. `sidecar/check.py` looks at what a frozen server can lose without any other sign: time zones, vendors, helpers, and that tools started from it load their own libraries.
2. `tauri build` compiles the shell and produces the installers under `src-tauri/target/release/bundle/`. On macOS it first builds the widgets for Apple silicon and Intel (`scripts/build-widgets.mjs`, named in `src-tauri/tauri.macos.conf.json`) and signs them with their own entitlements, ad hoc or with `APPLE_SIGNING_IDENTITY`; signing the app then seals them.

To build only some formats, run the steps separately, for example `pnpm --filter @thingprism/desktop sidecar` and then `pnpm --filter @thingprism/desktop tauri build --bundles app`.

PyInstaller needs a CPython built with a shared `libpython`. The python.org installers, the official Docker images and `actions/setup-python` all qualify. Set `UV_PYTHON` to choose the interpreter.

### Tests of the widgets

```bash
WIDGET_PICTURES=/tmp/widgets node apps/desktop/scripts/build-widgets.mjs --test
```

They check the rules, those they share with the board against the same cases as the page (`apps/web/src/features/board/cases.json`), and draw every widget in both sizes, both languages, light, dark and in one colour, as the system draws them behind windows. With `WIDGET_PICTURES` the pictures stay in that folder. What only the system can show, the gallery, a placed widget and 编辑小组件, is tried by hand. A build to try beside an installed app needs an identifier of its own (`tauri build --config '{"identifier": "…"}'`); the widgets follow it.

### Linux packages in Docker

You can build Linux packages without installing Rust locally:

```bash
make desktop-linux
```

This builds `.deb` and `.rpm` packages for the Docker host's architecture into `apps/desktop/dist/linux/`. It then installs the `.deb` in a clean Debian container, runs the smoke test under Xvfb, saves a screenshot to `apps/desktop/dist/linux/linux-desktop.png`, and runs the [WebView test](#webview-test) on the installed app.

### Smoke test

```bash
node apps/desktop/scripts/smoke.mjs apps/desktop/src-tauri/target/release/thingprism-desktop
```

The test starts the app with a temporary data folder and waits until the bundled server is healthy and the web UI is open. It then checks that first-run setup is pending, kills the app, and verifies that the server stopped and its processes exited as well. CI runs it on macOS, Windows and Linux (`.github/workflows/desktop.yml`).

The server gives its shutdown 15 seconds once the app is gone. If it has not finished by then, it writes every thread's stack to `shutdown-timeout.txt` in the data folder and exits anyway; the smoke test prints that file as a warning.

### WebView test

```bash
dbus-run-session -- xvfb-run -a -s '-screen 0 1280x860x24' \
  node apps/desktop/scripts/webview.mjs apps/desktop/src-tauri/target/release/thingprism-desktop
```

The smoke test only shows that the app starts; it has passed while every link that opens a new window did nothing. This test clicks in the app's web view through WebDriver ([tauri-driver](https://v2.tauri.app/develop/tests/webdriver/) with WebKitWebDriver), on a fresh app showing first-run setup, and checks what the shell does for the page (see [How it works](#how-it-works)):

- The `target="_blank"` link in the footer of the setup page, and `window.open()` from a click, hand their address to the system's opener exactly once. The app opens no window of its own and stays on its page.
- A `mailto:` link goes to the system's opener, and the page stays where it was.
- A `target="_blank"` link to the app's own server (`http://127.0.0.1:<port>/…`) opens in the app window and is not handed to the system.
- A file from the server, downloaded the way exports are, lands in the Downloads folder; the same download again is saved with ` (1)`; a file made in the page, the way recovery codes are, lands there too. Each time the page gets the `thingprism:download` event with the saved name and path, and shows the name.

Nothing in the app changes for the test. The system's opener is replaced in the app's environment by an `xdg-open` that comes first on its `PATH` (the first launcher the `open` crate tries) and writes each address to a file instead of opening it. The Downloads folder (through `user-dirs.dirs` in `XDG_CONFIG_HOME`), the web view's data and the logs are in a temporary folder.

Requirements: `cargo install tauri-driver --locked`, `WebKitWebDriver` (Debian and Ubuntu package `webkit2gtk-driver`), a display and a session bus.

Which checks run where, in the Desktop and Installers workflows:

| | Smoke test of the build | WebView test of the build | Install and smoke test of each package |
|---|---|---|---|
| macOS (Apple silicon, Intel) | yes | no: there is no WebDriver for WKWebView | `.dmg` |
| Windows x64 | yes | no, not yet (below); only when the Desktop workflow is run by hand with **webview-windows** | `-setup.exe`, `.msi` |
| Linux x64, arm64 | yes | yes | `.deb`, `.rpm`, `.AppImage` |

On macOS and Windows nothing tests links and downloads automatically yet: when a change touches how the shell handles new windows, navigation or downloads, click through them by hand there.

**Windows.** The script has a Windows path, which has not passed on the hosted runner yet, so pull requests and releases do not run it. Started through tauri-driver, msedgedriver launches the app itself and then could not attach to its WebView2 ("session not created: DevToolsActivePort file doesn't exist", on `windows-2025`). The script therefore starts the app itself, with remote debugging on (`WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=…`) and a web view data folder of its own (`WEBVIEW2_USER_DATA_FOLDER`), and attaches msedgedriver to it (`ms:edgeOptions.debuggerAddress`, the "attach" way in [Microsoft's WebView2 WebDriver guide](https://learn.microsoft.com/microsoft-edge/webview2/how-to/webdriver)). It gets msedgedriver of the installed WebView2 runtime's version (or `--native-driver <msedgedriver.exe>`), and replaces the system's opener with a `powershell.exe` built from `scripts/webview-opener.rs` with `rustc`, because the `open` crate opens links on Windows by running PowerShell with the address in `OPEN_RS_TARGET`. The Downloads folder is the user's; the test deletes its files there. To try it, run the Desktop workflow by hand with **webview-windows** ticked, or `node apps/desktop/scripts/webview.mjs <thingprism-desktop.exe>` on Windows. Once it passes there, run it in the Windows build job for pull requests and releases too (the `if:` of the WebView test step in `.github/workflows/desktop.yml`).

### Installed packages

```bash
bash apps/desktop/scripts/installed.sh <package>
```

This installs a package the way a user does and runs the smoke test on the installed app: a `.dmg` is copied to `/Applications` and checked by Gatekeeper as a download, the Windows installers run silently, `.deb` and `.rpm` are installed in clean Ubuntu 24.04, Debian 12 and Fedora 42 containers, and an `.AppImage` runs as downloaded. After every desktop build, the Installers workflow (`.github/workflows/installers.yml`) does this for each package on a clean runner, so a release only ships packages that installed and started. Run that workflow by hand to test a published release.

## Releases

`.github/workflows/desktop.yml` builds and smoke-tests every target on pull requests into `main`, inside the Release workflow, and when it is started by hand on a branch, then installs and starts each package on a clean runner. Each target uploads its installers as the artifact `desktop-<target>`, with the file names they have on the release, together with its update packages (the macOS `.app.tar.gz`, the Windows installers, the AppImage) and their `.sig` signatures. `scripts/release/desktop-assets.mjs` defines the targets (`macos-aarch64`, `macos-x64`, `windows-x64`, `linux-x64`, `linux-arm64`), the bundles each builds, and the installers each must produce. The Release workflow checks the complete set, writes the update manifests (`scripts/release/updater-manifest.mjs`) and checks every signature in them, adds `SHA256SUMS.txt` and attaches them to the GitHub release together with the Docker image. See [docs/release-maintenance.md](../../docs/release-maintenance.md).

## Development

`pnpm --filter @thingprism/desktop dev` runs the shell in development mode against the sidecar in `src-tauri/binaries/`. Build the sidecar once with `pnpm --filter @thingprism/desktop sidecar`. For work on the web UI itself, `make dev` at the repository root is faster.

The app icons are generated from `src-tauri/icons/app-icon.svg`. That file comes from `scripts/brand/generate.py`.

```bash
pnpm --filter @thingprism/desktop tauri icon src-tauri/icons/app-icon.svg
```

Afterwards, delete the `android/`, `ios/` and `Square*` outputs, which the app does not use.

## Environment variables

| Variable | Effect |
|----------|--------|
| `THINGPRISM_DATA_DIR` | Use this data folder instead of the OS app-data folder (useful for testing or a portable setup) |
| `THINGPRISM_DESKTOP_PORT` | Run the server on this port instead of a free one |
