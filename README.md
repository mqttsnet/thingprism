<div align="center">

<a href="https://github.com/mqttsnet/thingprism">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img src="docs/images/logo.svg" alt="ThingPrism" width="360">
  </picture>
</a>

# ThingPrism

**One place for all your AI accounts: quota at a glance, account pools, a proxy per account, several windows at once, and one gateway for your other apps**

English | [简体中文](README.zh-CN.md) | [日本語](README.ja.md) | [한국어](README.ko.md)

[![CI](https://img.shields.io/github/actions/workflow/status/mqttsnet/thingprism/ci.yml?branch=main&style=flat-square&label=CI)](https://github.com/mqttsnet/thingprism/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![Vue](https://img.shields.io/badge/Vue-3.5-4FC08D?style=flat-square&logo=vuedotjs&logoColor=white)](https://vuejs.org/)
[![Tauri](https://img.shields.io/badge/Tauri-2-24C8D8?style=flat-square&logo=tauri&logoColor=white)](https://tauri.app/)
[![Database](https://img.shields.io/badge/DB-SQLite%20%7C%20PostgreSQL-336791?style=flat-square&logo=postgresql&logoColor=white)](docs/architecture.md)
[![Docker Hub](https://img.shields.io/docker/v/mqttsnet/thingprism?sort=semver&style=flat-square&logo=docker&logoColor=white&label=Docker%20Hub)](https://hub.docker.com/r/mqttsnet/thingprism)
[![License](https://img.shields.io/badge/License-Apache%202.0-blue?style=flat-square)](LICENSE)
[![GitHub Stars](https://img.shields.io/github/stars/mqttsnet/thingprism?style=flat-square)](https://github.com/mqttsnet/thingprism/stargazers)
[![GitHub Forks](https://img.shields.io/github/forks/mqttsnet/thingprism?style=flat-square)](https://github.com/mqttsnet/thingprism/network/members)

<br>

[![Website](https://img.shields.io/badge/Website-mqttsnet.com-FB9678?style=for-the-badge)](https://mqttsnet.com)
[![GitHub](https://img.shields.io/badge/GitHub-mqttsnet/thingprism-181717?style=for-the-badge&logo=github)](https://github.com/mqttsnet/thingprism)
[![Docs](https://img.shields.io/badge/Docs-Architecture-2EA44F?style=for-the-badge)](docs/architecture.md)

</div>

---

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/overview-en-dark.png">
  <img src="docs/images/overview-en-light.png" alt="The overview: which tool uses which account right now, and what is left of every quota. Demo data.">
</picture>

<sub>The overview: which tool uses which account right now, and what is left of every quota. Demo data.</sub>

## About

A prism turns one beam of light into many colours. ThingPrism is one entrance to many AI accounts: subscriptions of OpenAI and Claude, and API keys of many vendors and of any compatible API.

Add each account once. See what is left of every quota, let a pool pick the right account, give each account its own proxy and its own space, and carry on with the same conversation after a switch. Everything stays on your computer; a team can share one server.

Accounts are used in three ways:

| | Work | Chat | Gateway |
|---|---|---|---|
| What for | Let AI do things on your computer: code, documents, files | Ask and talk, as on the vendor's website | Give AI to your other apps |
| How | Starts the vendor's own command line, for Codex also the desktop app | Opens the vendor's own website, in a separate space for each account | One address and one key, with the OpenAI, Anthropic and Gemini protocols |
| With | Codex, Claude Code, Kimi Code, Grok Build, OpenCode, GitHub Copilot, Antigravity | ChatGPT, Claude, Gemini, Copilot, Grok, Perplexity, Doubao, Qwen, Kimi, DeepSeek and more | API keys of OpenAI, Claude, Google, Grok, DeepSeek, Qwen, Kimi, Zhipu, Doubao, MiniMax, Mistral, OpenRouter, Ollama and any compatible API |

Signing in is always done by the official programs and websites. ThingPrism does not copy sign-ins between computers, though you can move one of your own to another of your computers, and does not record what you talk about.

**Desktop app or Docker?** The official tools and websites need a computer with a screen, so for your own accounts install the [desktop app](#desktop-app-macos-windows-linux). The Docker image is the server: the gateway, API keys and the team, and the computers [connected to it](#connect-your-own-computer). It contains none of the official tools.

## Architecture

```mermaid
flowchart LR
  subgraph C["Clients"]
    WEB["Web UI<br/>Vue 3"]
    DESK["Desktop app<br/>macOS · Windows · Linux"]
  end
  APPS(["Your other apps"])
  subgraph Server["ThingPrism server · Python"]
    API["api<br/>accounts, pools, proxies"]
    WORKER["worker<br/>quota and jobs"]
    RUNNER["runner<br/>starts the official tools"]
    GW["gateway<br/>OpenAI, Anthropic and Gemini protocols"]
  end
  DB[("SQLite / PostgreSQL")]
  WEB --> API
  DESK --> API
  API --> DB
  WORKER --> DB
  RUNNER --> API
  RUNNER --> TOOLS(["Official tools"])
  TOOLS -- per-account proxy --> AI(["AI vendors"])
  APPS --> GW
  GW -- API key --> AI
```

One image runs every role. `thingprism all`, the default, serves the API and web UI and works on the computer it runs on, in one process; personal mode, team mode and the desktop app all start it. A desktop app can work for a server as well: it connects to it by itself and starts the official tools on its own computer. See [Architecture](docs/architecture.md).

## Core Features

| Feature | Description |
|---------|-------------|
| **Accounts** | Grouped by vendor; quota, reset time, plan, tags and state in one list. Several ways to sign in, whatever the vendor offers: browser, copied link, device code, API key, or the sign-in already on this computer |
| **Pools** | Put several of your own accounts together. Four ways to choose, limits before a quota runs dry, cool-down after errors, and a clear reason for every choice |
| **Work** | Open several windows of the same tool, each with its own account. Start fresh, copy an existing setup, or use the original one. Switch accounts and go on with the same conversation. A window can also run in ThingPrism's own terminal and be used from the page, on this computer or another one |
| **Proxies** | One exit per account, with country, latency history and IP quality. If a proxy fails or changes country, its accounts pause; they never fall back to a direct connection |
| **Chat** | The vendors' own websites, each account signed in for itself, in the desktop app or in a window of your Chrome or Edge |
| **Separate space** | Each account has its own directory, browser data and settings. Time zone and language follow the proxy and can be changed. A check shows what a website would see |
| **Computers** | Connect your own computers to a server and work with the accounts on them. Take accounts to another computer in a file locked with a password |
| **Sync** | Keep one list on all your computers: accounts, tags, notes, proxies and pools. It is encrypted before it passes through a server, and neither the server nor whoever runs it can read it |
| **Always in view** | Rest the pointer on the menu bar icon to see your quotas, put the figures you choose on a floating board, or use widgets on a Mac. Notifications say who it is about, what happened, and have a button for the next step |
| **Gateway** | One address and one key for your other apps, speaking the OpenAI, Anthropic and Gemini protocols, with a fallback order and a token limit per app. It uses API keys, not subscription sign-ins |
| **Skills and MCP** | One list for Codex, Claude Code and the others: what you add in one tool shows up here, and you choose which tool uses it |
| **Usage** | Tokens by account, project and model, with input, cache, output and reasoning counted separately |
| **Logs** | One action, one entry: each step, what failed, why, and a button to fix it. Keys, passwords and conversations are never written down |
| **Backup** | A backup every day, restored from the page (on PostgreSQL with a command), and downloads locked with a password. Sign-ins of subscriptions are never in it |
| **Team** | Several people share one server: owner, admin, member and viewer roles, invitations, shared pools and proxies, seats the company bought, and a monthly limit. Conversations and members' own accounts stay private |
| **Languages** | English and Simplified Chinese |

## Tech Stack

![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.165-009688?style=flat-square&logo=fastapi&logoColor=white)
![SQLAlchemy](https://img.shields.io/badge/SQLAlchemy-2.1-D71F00?style=flat-square&logo=sqlalchemy&logoColor=white)
![Alembic](https://img.shields.io/badge/Alembic-1.20-6BA81E?style=flat-square)
![Pydantic](https://img.shields.io/badge/Pydantic-2-E92063?style=flat-square&logo=pydantic&logoColor=white)
![Vue](https://img.shields.io/badge/Vue-3.5-4FC08D?style=flat-square&logo=vuedotjs&logoColor=white)
![TypeScript](https://img.shields.io/badge/TypeScript-5.9-3178C6?style=flat-square&logo=typescript&logoColor=white)
![Vite](https://img.shields.io/badge/Vite-8-646CFF?style=flat-square&logo=vite&logoColor=white)
![Naive UI](https://img.shields.io/badge/Naive%20UI-2.45-18A058?style=flat-square)
![SQLite](https://img.shields.io/badge/SQLite-3-003B57?style=flat-square&logo=sqlite&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-17-4169E1?style=flat-square&logo=postgresql&logoColor=white)
![Tauri](https://img.shields.io/badge/Tauri-2-24C8D8?style=flat-square&logo=tauri&logoColor=white)
![Playwright](https://img.shields.io/badge/Playwright-1.65-2EAD33?style=flat-square&logo=playwright&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white)

## Quick Start

### Requirements

| Component | Version | Needed for |
|-----------|---------|------------|
| Docker | 24+ with Compose v2 | Running ThingPrism, development, end-to-end tests |
| Node.js | 22 or 24, with corepack | Frontend development, desktop builds |
| uv | 0.13+ | Optional. Without it, backend commands run in the dev container |
| Rust | stable | Desktop builds only |

Running ThingPrism needs only Docker. The rest is for development.

### Personal mode (Docker, SQLite)

The quickest start is the prebuilt image from Docker Hub ([`mqttsnet/thingprism`](https://hub.docker.com/r/mqttsnet/thingprism), linux/amd64 and linux/arm64):

```bash
docker run -d --name thingprism --restart unless-stopped -p 127.0.0.1:8736:8736 -v thingprism-data:/data mqttsnet/thingprism:latest
docker exec thingprism cat /data/setup-token
```

Open <http://127.0.0.1:8736> and create the first administrator with the setup token. The database, the account spaces and the service key are kept in the `thingprism-data` volume.

With Compose, from a clone of this repository:

```bash
git clone https://github.com/mqttsnet/thingprism.git
cd thingprism
docker compose -f deploy/compose/compose.yaml up -d
docker compose -f deploy/compose/compose.yaml exec thingprism cat /data/setup-token
```

To run your own build instead, use `make image && make up`.

### Team mode (Docker, PostgreSQL)

```bash
export THINGPRISM_DB_PASSWORD='choose-a-strong-password'
docker compose -f deploy/compose/compose.team.yaml up -d
```

Set `THINGPRISM_IMAGE=thingprism:local` to run your own build. The service listens on `127.0.0.1:8736`. Before you expose it to other machines, put an HTTPS reverse proxy in front, set `THINGPRISM_BIND=0.0.0.0` and `THINGPRISM_COOKIE_SECURE=true`. If the proxy runs on the host or in another container, set `THINGPRISM_FORWARDED_ALLOW_IPS` to its address (for example the Docker gateway) so that the security log and the sign-in limits see the visitor's address instead of the proxy's. The proxy has to append the visitor's address to `X-Forwarded-For`, not pass on what the visitor sent; without both, a gateway that is open to this computer or the local network only answers nobody behind the proxy.

In team mode members cannot enter addresses in the server's own network (model services, MCP servers, proxies). Set `THINGPRISM_ALLOW_PRIVATE_ADDRESSES=true` to allow them.

Everyone can turn on two-step sign-in with an authenticator app under 我的账户 → 两步验证 (My account → Two-step verification), where they also see their signed-in devices and recent sign-ins. Super admins read every sign-in and user change under 设置 → 管理 → 安全日志 (Settings → Administration → Security log). Someone who lost both their phone and their recovery codes is unlocked by a super admin on the users page, or on the server with `docker compose exec thingprism thingprism users reset-mfa <email>`.

API keys and proxy passwords are stored encrypted with a service key. Without `THINGPRISM_SECRET_KEY` (at least 16 characters) or `THINGPRISM_SECRET_KEY_FILE`, ThingPrism generates one in `/data/secret-key`; back it up with the data volume. If the key changes, administrators have to enter the API keys again.

Optional: sign in with Google or GitHub. Create an OAuth client of type "Web application" in the Google Cloud console, or an OAuth app on GitHub, with the callback URL `https://<your-host>/api/auth/oauth/google/callback` (`…/github/callback` for GitHub). Then set `THINGPRISM_PUBLIC_URL=https://<your-host>` and either `THINGPRISM_GOOGLE_CLIENT_ID` and `THINGPRISM_GOOGLE_CLIENT_SECRET`, or `THINGPRISM_GITHUB_CLIENT_ID` and `THINGPRISM_GITHUB_CLIENT_SECRET` (plus `THINGPRISM_GITHUB_URL` for GitHub Enterprise Server). These accounts never create users: an account whose verified email matches a user is linked on its first sign-in; otherwise sign in with the password and link it under 我的账户 → 第三方登录 (My account → Other ways to sign in).

Optional: let people sign up. The first administrator is the super admin. At first-run setup, and later under 设置 → 管理 → 注册与登录 (Settings → Administration → Sign-up and sign-in), they choose who may sign up: nobody (admins create accounts, workspaces invite members), people with a sign-up link, or anyone, optionally after an admin approves them. Platform admins hand out sign-up links (with a use limit and an expiry) under 注册链接 (Sign-up links), approve, disable and reset users under 用户 (Users), and decide under 工作区 (Workspaces) which features each workspace gets and how many members and accounts it may have; they see who owns a workspace and how big it is, never its content. To confirm addresses with an emailed code, configure outgoing mail with `THINGPRISM_SMTP_HOST`, `THINGPRISM_SMTP_PORT` (default 587), `THINGPRISM_SMTP_SECURITY` (`starttls` by default, or `ssl`, `none`), `THINGPRISM_SMTP_USERNAME`, `THINGPRISM_SMTP_PASSWORD` and `THINGPRISM_MAIL_FROM`. This mail server only sends sign-up codes, approval notices and test mail; invitations and notifications go through the mail service each workspace sets under 设置 → 管理 → 发信邮箱 (Settings → Administration → Mail server). If the only super admin is locked out, run `docker compose exec thingprism thingprism users reset-password <email> --stdin` or `users set-role <email> superadmin`.

### Connect your own computer

OpenAI and Claude accounts live on the computers of the people, not in the container:

1. On the server, open 设置 → 电脑 → 连接电脑 (Settings → Computers → Connect a computer) and copy the link. It works once, for ten minutes.
2. On your computer, install the [desktop app](#desktop-app-macos-windows-linux), open 设置 → 电脑 → 连接到服务器 (Settings → Computers → Connect to a server) and paste it.

A Linux computer without a screen (a server or a NAS, x64 or arm64) needs no desktop app: in the same dialog choose 没有屏幕 (Without one), copy the line and run it in a terminal there. The program comes from this project's GitHub release, is checked against its checksum and goes into your own folder (`~/.thingprism`, `~/.local/bin`), without root. It works in the background. With systemd it connects again by itself after a restart; without, it tells you which line to run at boot. On that computer:

| Command | What it does |
|---------|--------------|
| `thingprism open` | Lists the windows of this computer, to choose one |
| `thingprism open <window>` | Opens a window in this terminal, with the checks of the button on the page: not without its proxy. Ctrl+] leaves, and the window goes on |
| `thingprism attach <window>` | Shows a window that is open already |
| `thingprism update` | Changes to the newest version. Open windows are not touched |
| `thingprism uninstall` | Disconnects every server and removes the program and what starts it. Sign-ins stay, unless you add `--forget` |

It needs glibc 2.28 or later: Debian 10, Ubuntu 20.04, RHEL 8 and up. Alpine is not supported yet. Where GitHub cannot be reached, `THINGPRISM_MIRROR` says where else to fetch the program from. Always take the script itself from the official address: the checksums are in it. For a computer that cannot open GitHub at all, follow the three steps under “GitHub cannot be opened?” on the page: download `connect.sh` and the program on another computer, copy them over, and run the line it gives in that folder. To update, do the same with the files of the new version and run `THINGPRISM_FROM=. sh connect.sh --update`.

The computer belongs to you. Sign-ins stay on it, kept apart from your own accounts in the app. The computer calls the server, so nothing has to be opened on your router. A server outside your own network needs HTTPS. You can disconnect at any time, on either side.

### Upgrading

```bash
docker compose -f deploy/compose/compose.yaml pull
docker compose -f deploy/compose/compose.yaml up -d
```

Migrations run when the new version starts. On SQLite the database is backed up to `/data/backups/` first. On PostgreSQL, use `pg_dump` or `thingprism backup` (below) yourself. Migrations happen completely or not at all: after a failure or a power cut the database is as it was, and the log says why and what to do. With `docker run`, pull the image and recreate the container on the same volume. Downgrades are not supported: if the database was migrated by a newer build or by one from another branch, the server does not start; it logs which build migrated it and where the newest backup is, then exits. Upgrades are tested before every release, on SQLite and on PostgreSQL. See [Release and maintenance](docs/release-maintenance.md).

**Backup and restore.** `docker compose exec -T thingprism thingprism backup -o - > thingprism-backup.tar.gz` writes the database and the generated secret key into one file while the server runs (SQLite or PostgreSQL; a backup of either restores into either). To restore into an installation without data, run `docker compose stop thingprism`, then `docker compose run --rm -T thingprism thingprism restore - < thingprism-backup.tar.gz`, then `docker compose up -d`. Sign-ins of subscriptions are not in it: they exist only on each computer, so sign in once more after moving to another one. The file opens the stored keys and passwords: keep it safe. See 备份与恢复 in [Release and maintenance](docs/release-maintenance.md).

ThingPrism tells super admins when a new release is out (设置 → 关于, Settings → About, sets how often it looks, daily by default, and whether release candidates count) and shows how to update this installation. It never updates itself. Next to an official tool on a computer it also says when there is a newer version of it, which it asks the npm registry for once a day. Set `THINGPRISM_UPDATE_CHECK=false` to turn both off. Other installations:

- **Built from source** (`make image && make up`): run `make update` in the checkout. It moves to the newest release tag (`TAG=vX.Y.Z` for another), rebuilds the image and restarts personal mode. It stops without changing anything if the checkout has local changes or commits that are not in the release. Running without Docker, use `scripts/update-source.sh --native`. Data stays in the volume, or in `.data/` (`THINGPRISM_DATA_DIR`) for a native run.
- **Desktop app**: install the new package over the old one; the data directory is kept.

### Desktop app (macOS, Windows, Linux)

Download the installer for your system from the [latest release](https://github.com/mqttsnet/thingprism/releases/latest): `.dmg` for macOS (Apple silicon or Intel), `-setup.exe` or `.msi` for Windows x64, and `.deb`, `.rpm` or `.AppImage` for Linux x64 and arm64. Check a download against the release's `SHA256SUMS.txt`. The installers are not code-signed yet, so the system stops them once:

- **macOS**: drag ThingPrism into Applications and open it. When macOS says it cannot verify the app, choose **Done**, then go to **System Settings → Privacy & Security**, scroll down to ThingPrism, choose **Open Anyway**, and **Open** when the message appears again. This is needed once. Instead, you can run `xattr -dr com.apple.quarantine /Applications/ThingPrism.app` once in Terminal. The first start can take up to a minute while macOS checks the app.
- **Windows**: when SmartScreen warns, choose **More info → Run anyway**.
- **Linux**: the `.AppImage` needs FUSE 2 (`libfuse2t64` on Ubuntu 24.04, `libfuse2` on Ubuntu 22.04 and Debian, `fuse-libs` on Fedora) and execute permission (`chmod +x`). The `.deb` and `.rpm` install what they need.

To build the installers yourself:

```bash
pnpm install
pnpm --filter @thingprism/desktop build
```

The build bundles the server and web UI into a sidecar and produces the native installers under `apps/desktop/src-tauri/target/release/bundle/`. To build the Linux packages without a local Rust toolchain, run `make desktop-linux` (Docker). See [apps/desktop](apps/desktop/README.md).

### Mobile apps (iOS, Android)

The phone apps connect to your ThingPrism server (Docker or desktop) and show its web UI, laid out for phones with a tab bar and iOS-style navigation; they keep no data of their own. The same layout is used when you open ThingPrism in a phone browser. Download them from the [latest release](https://github.com/mqttsnet/thingprism/releases/latest), then enter the address you open ThingPrism at in a browser. To connect from a phone on your home network, start the server with `THINGPRISM_BIND=0.0.0.0`.

- **iOS**: the `.ipa` is not signed. Sign it yourself before installing, with a self-signing app on the phone, AltStore or Sideloadly with your Apple ID, or your own certificate.
- **Android**: install the `.apk`; allow your browser or file manager to install apps when Android asks.

To build them yourself, see [apps/mobile](apps/mobile/README.md).

### Development

```bash
make dev       # API with hot reload + Vite at http://127.0.0.1:5173 (setup token: thingprism-dev)
make check     # format, lint, types, unit tests, OpenAPI contract, version sync
make test-pg   # backend tests on PostgreSQL
make image && make smoke && make upgrade-release && make e2e   # image smoke test, upgrade from the published images, browser tests on SQLite and PostgreSQL
```

Run `make help` for every target.

## Project Structure

```
thingprism/
├── apps/
│   ├── web/                # Web UI (Vue 3, Naive UI); src/features/<name>/ holds one product area
│   ├── desktop/            # Desktop shell (Tauri 2) that runs the server as a sidecar
│   └── mobile/             # iOS and Android shell (Capacitor) that connects to a server
├── server/
│   └── src/thingprism/
│       ├── core/           # config, database, IDs, errors, security, migrations
│       ├── modules/        # one package per domain: api, service, models, schemas
│       ├── runner/         # work on a computer: account spaces, sign-ins, starting the official tools
│       ├── integrations/   # AI vendors (one folder each), proxies, model protocols, tool settings, mail
│       └── migrations/     # Alembic, forward-only
├── contracts/              # OpenAPI document generated from the server
├── e2e/                    # Playwright browser tests against the Docker image
├── deploy/
│   ├── docker/             # runtime image
│   └── compose/            # personal, team and development stacks
├── docs/                   # architecture and release documents (Chinese)
└── scripts/                # version sync, image smoke test, upgrade rehearsal, releases
```

## Documentation

| Document | Contents |
|----------|----------|
| [Architecture](docs/architecture.md) | Deployment modes, modules, the boundaries of accounts and proxies, security, tech stack, local verification |
| [Release and maintenance](docs/release-maintenance.md) | Image and desktop releases, upgrades, backups, recovery |

The documents are written in Chinese. Contributor conventions are in [AGENTS.md](AGENTS.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

## Roadmap

| Version | Scope | Status |
|---------|-------|--------|
| 0.1 | Accounts, pools, proxies, Work, Chat, gateway, skills and MCP, usage, logs, teams, connected computers; desktop apps for macOS, Windows and Linux, and Docker | Released |
| 0.2 | Sync between computers, a glance at the menu bar, the floating board, widgets for the Mac, quota resets and workspaces of Codex, keys from CC Switch | Current |
| Later | Connecting computers without a screen, more official tools, operating your computers from a phone | In development |

## Use and Licensing

ThingPrism is released under the [Apache License 2.0](LICENSE). You may use, modify and distribute it, including commercially, under the terms of that license.

Use ThingPrism only with accounts you own or are authorized to use, and follow each vendor's terms. ThingPrism does not include fingerprint spoofing, anti-detection, captcha solving or scraping, does not resell or share subscriptions, and contributions that add these will not be accepted. Product names and logos belong to their owners; ThingPrism is not affiliated with them.

## Star History

<a href="https://star-history.com/#mqttsnet/thingprism&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=mqttsnet/thingprism&type=Date&theme=dark" />
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=mqttsnet/thingprism&type=Date" />
    <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=mqttsnet/thingprism&type=Date" />
  </picture>
</a>

## Contributors

<a href="https://github.com/mqttsnet/thingprism/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=mqttsnet/thingprism&max=100&columns=12" alt="Contributors" />
</a>

Contributions are welcome. Read the [Contributor Guide](CONTRIBUTING.md) before opening a pull request.

## Contact

- Bug reports and feature requests: [GitHub Issues](https://github.com/mqttsnet/thingprism/issues)
- Pull requests: [GitHub Pull Requests](https://github.com/mqttsnet/thingprism/pulls)
- Business inquiries: [mqttsnet@163.com](mailto:mqttsnet@163.com)

GitHub Issues is the only official channel for bug reports and feature requests.

## Related Projects

- [thinglinks](https://github.com/mqttsnet/thinglinks): multi-tenant cloud IoT platform from the MqttsNet community

---

<div align="center">

Copyright &copy; 2026-present [MqttsNet](https://mqttsnet.com). Licensed under the [Apache License 2.0](LICENSE).

</div>
