---
name: try-the-desktop-app
description: Build the desktop app from a working copy and try it on a real Mac beside an installed ThingPrism, without touching that one or its data, and take everything away again. Use it after changing apps/desktop, or for what only the real app shows, such as the tray, notifications, the floating board, official pages and links.
---

# Try the desktop app beside an installed one

An app is recognised by its identifier. With the one of ThingPrism a trial would share its data, its web storage and its "only one at a time", and could take its links. So a trial has its own.

What the build needs is in [apps/desktop/README.md](../../../apps/desktop/README.md). On somebody's computer, ask before installing tools, and before moving their pointer or going full screen.

## Build

1. `apps/desktop/.build/trial.json` (the folder is ignored by git):

   ```json
   {
     "identifier": "com.mqttsnet.thingprism.trial",
     "productName": "ThingPrism Trial",
     "plugins": { "deep-link": { "desktop": { "schemes": [] } }, "updater": { "endpoints": [] } }
   }
   ```

   No links, or `thingprism://` could open the trial from then on. No updates, or it would offer to replace itself with the released app.
2. In `apps/desktop`: `pnpm sidecar`, then `pnpm tauri build --bundles app --config .build/trial.json`. After a change in the shell alone, the second is enough.
3. Put `ThingPrism Trial.app` from `src-tauri/target/release/bundle/macos/` into a folder that stays, not a temporary one: macOS refuses notifications there.

## Start

From a terminal, so that it can be told where to keep things:

```bash
THINGPRISM_RUNNER_DIR="$HOME/.thingprism-trial" \
  ".../ThingPrism Trial.app/Contents/MacOS/thingprism-desktop"
```

- Its database follows the identifier. The folders of accounts do not: without `THINGPRISM_RUNNER_DIR` they are those of the installed app (`~/.thingprism`). Keep the path short, as some tools fail on long ones.
- It still finds the official tools of this computer and who is signed in there. Add nothing from that; use invented accounts and the stand-ins of `server/tests/fake_tools`.
- Set no port. That one is chosen and kept is something to look at, too.

## Look

The first start and the second one. Closing the window and opening it from the tray. The same with the window hidden for some minutes. A real pointer, a full-screen app beside it, light and dark. What you did not try, say so.

## Take it away

1. Quit it, then take it out of the list of apps, before it is deleted:
   `/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -u "<the app>"`
2. Delete the app, `~/.thingprism-trial`, and what carries exactly this identifier in `~/Library`: `Application Support`, `Caches`, `Logs`, `WebKit`, `HTTPStorages`, `Preferences`, `Saved Application State`. A key somebody typed in is in there, sealed. Read each path before deleting it: the installed app's ends one word earlier.
3. Press a `thingprism://` link, or ask the system: it has to open the installed app.
