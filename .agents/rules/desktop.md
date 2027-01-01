# Rules for the shells (`apps/desktop`, `apps/mobile`)

Read this before changing a shell. How they are made, and what was measured on which system, is in [apps/desktop/README.md](../../apps/desktop/README.md) and [apps/mobile/README.md](../../apps/mobile/README.md). Keep both true: when something was tried on another system, say so there.

## What a shell is for

- It has no product logic. The page decides what the tray, a notification or the floating board says, in the language of the interface, and hears what was pressed. Something that could be done in the page or in the server is done there.
- Pages get only the Tauri permissions they need, by name. Never the shell, never files, and no plugin that brings its own script for links.
- What a system cannot do is left out of the settings there. What it does differently has its own word ([words.md](words.md)).
- Nobody looks most of the time. A hidden window asks its own server at most once a minute.

## Official pages

- An official page is a stranger: no commands of ours, no address of ours, its own data for every account.
- An account with a proxy opens inside the app only on a system where somebody has measured that nothing goes past the proxy. It is written on both sides, `HOLDS_THE_PROXY` in `src-tauri/src/views/` and `measured_tight` in `integrations/environment/engines.py`. Not measured means no.
- Measure it, and do not conclude it from a setting: count what arrives beside the proxy, also with a proxy that is dead. Where the computer itself has a VPN or a system proxy, the port a program connects to proves nothing; compare the address the site sees.

## What others rely on

- The port stays the same from start to start (`port.rs`): other programs have the gateway's address, and for a web view another port is another site, where nothing is remembered.
- Relays and terminals of open windows go on when the app is closed or updated. Whatever they need must not lie in a folder that goes with the app.
- The addresses and the key for updates in `tauri.conf.json` never change. Installed apps know only these.

## Before it is done

- `cargo fmt --check`, and `cargo clippy --locked --all-targets -- -D warnings` for macOS and for Linux.
- Pull requests into `dev` do not build the shells. Run it on your branch: `gh workflow run desktop.yml --ref <branch>`, or `mobile.yml`.
- Try it with a real pointer on a real system: [try-the-desktop-app](../skills/try-the-desktop-app/SKILL.md). Say for each system whether it was tried, only compiled, or neither.
