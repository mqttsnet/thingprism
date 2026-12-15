<div align="center">

<a href="https://github.com/mqttsnet/thingprism">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img src="docs/images/logo.svg" alt="ThingPrism" width="360">
  </picture>
</a>

# ThingPrism

**Self-hosted AI operations automation platform: AI Tasks & MCP · Isolated Accounts · Content Creation & Distribution · Users, Workspaces & Permissions**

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

> [!NOTE]
> ThingPrism 0.0.9 is a preview. Milestones M0–M5 are complete except the 1.0 release. Publishing to Xiaohongshu, Douyin, Kuaishou and Xianyu is tested against simulated platform pages, not yet against real platform accounts. Instagram, Facebook, Threads, X, LinkedIn, TikTok, YouTube, Pinterest and Bluesky are published through their official APIs and tested against stand-in APIs only, not yet against the real platforms. Keep backups and do not rely on it for production data yet.

## About

ThingPrism is a self-hosted platform where AI and automation do a team's recurring operations work across platforms, while people authorize, confirm and take over. Users and sign-up, workspaces (each team's data kept apart), roles and permissions, platform accounts with isolated environments, AI tasks and MCP are shared by every module, and a platform admin decides which modules each workspace gets. The first module is content creation and distribution, for individuals and teams who publish text-and-image content on several platforms.

**Supported platforms**, published through each platform's website:

![Xiaohongshu](https://img.shields.io/badge/%E5%B0%8F%E7%BA%A2%E4%B9%A6-FF2442?style=for-the-badge&logo=xiaohongshu&logoColor=white) ![Douyin](https://img.shields.io/badge/%E6%8A%96%E9%9F%B3-000000?style=for-the-badge&logo=tiktok&logoColor=white) ![Kuaishou](https://img.shields.io/badge/%E5%BF%AB%E6%89%8B-FF4906?style=for-the-badge&logo=kuaishou&logoColor=white) ![Xianyu](https://img.shields.io/badge/%E9%97%B2%E9%B1%BC-FFE60F?style=for-the-badge)

**Overseas platforms**, published through each platform's official API (no browser needed):

![Instagram](https://img.shields.io/badge/Instagram-E4405F?style=for-the-badge&logo=instagram&logoColor=white) ![Facebook](https://img.shields.io/badge/Facebook-0866FF?style=for-the-badge&logo=facebook&logoColor=white) ![Threads](https://img.shields.io/badge/Threads-000000?style=for-the-badge&logo=threads&logoColor=white) ![X](https://img.shields.io/badge/X-000000?style=for-the-badge&logo=x&logoColor=white) ![LinkedIn](https://img.shields.io/badge/LinkedIn-0A66C2?style=for-the-badge&logo=linkedin&logoColor=white) ![TikTok](https://img.shields.io/badge/TikTok-000000?style=for-the-badge&logo=tiktok&logoColor=white) ![YouTube](https://img.shields.io/badge/YouTube-FF0000?style=for-the-badge&logo=youtube&logoColor=white) ![Pinterest](https://img.shields.io/badge/Pinterest-BD081C?style=for-the-badge&logo=pinterest&logoColor=white) ![Bluesky](https://img.shields.io/badge/Bluesky-0285FF?style=for-the-badge&logo=bluesky&logoColor=white)

Each piece of content is a **work**. You write and revise it, and every saved revision is kept. From that one master you derive a **variant** for each platform, checked against that platform's fields and limits. Each variant is published through a **platform account**. An account on a website-published platform has its own browser environment and its own proxy, and runs on a **runner**: the server itself or another computer. An account on an overseas platform is authorized once and published by the server through the official API. Logins and verifications are always completed by a person, and a publishing job never submits the same content twice.

Writing needs no platform account, no AI model and no internet access. ThingPrism runs as a single Docker container on SQLite for one person, on PostgreSQL for a team, or as a desktop app on macOS, Windows and Linux.

## Screenshots

Captured from the Docker image with made-up data (`make screenshots`).

<p align="center"><img src="docs/images/screenshots/workbench.png" alt="Workbench" width="100%"><br><sub>Workbench: what needs you, the numbers, and the next posts</sub></p>

<table>
  <tr>
    <td width="50%"><img src="docs/images/screenshots/editor.png" alt="Editor" width="100%"><br><sub>Writing the master</sub></td>
    <td width="50%"><img src="docs/images/screenshots/variant.png" alt="Variant" width="100%"><br><sub>A Xiaohongshu variant with its checks and phone preview</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/screenshots/accounts.png" alt="Accounts" width="100%"><br><sub>Platform accounts</sub></td>
    <td width="50%"><img src="docs/images/screenshots/calendar.png" alt="Calendar" width="100%"><br><sub>Schedule calendar</sub></td>
  </tr>
</table>

## Architecture

```mermaid
flowchart LR
  subgraph Clients
    WEB["Web UI<br/>Vue 3"]
    DESK["Desktop app<br/>Tauri 2"]
  end
  subgraph Server["ThingPrism server · Python"]
    API["api<br/>FastAPI"]
    WORKER["worker<br/>jobs and schedules"]
    RUNNER["runner<br/>browser environments"]
  end
  DB[("SQLite / PostgreSQL")]
  BLOB[("Blob storage")]
  WEB --> API
  DESK --> API
  API --> DB
  API --> BLOB
  WORKER --> DB
  RUNNER -- leases --> API
  RUNNER -- per-account proxy --> PLATFORMS(["Content platforms"])
  WORKER -- official APIs --> OVERSEAS(["Overseas platforms"])
```

One image runs every role. `thingprism all`, the default, serves the API and web UI, runs the schedule and a built-in runner in one process; personal mode, team mode and the desktop app all start it. `thingprism runner` runs a runner on another computer. A runner connects out to the server, so it can sit behind NAT. See [Architecture](docs/architecture.md).

## Core Features

| Feature | Description |
|---------|-------------|
| **Works and revisions** | Rich text-and-image editor; drafts that detect conflicting edits across windows; immutable saved revisions you can restore |
| **Assets and export** | Image library with content-addressed storage; images in use cannot be deleted. Export to offline HTML, Markdown and plain text |
| **AI assistance** | Any OpenAI-compatible model writes outlines and first drafts and rewrites a selection. Its output becomes a suggestion and changes nothing until you accept it |
| **AI tasks** | Describe a job in a sentence and the AI does it with ThingPrism's own tools: look things up, draft, derive variants, check logins, schedule publishes, each step in view. Publishing always waits for your approval and text changes arrive as suggestions. Tasks can run daily or weekly, with templates for routine chores |
| **MCP server** | Claude Code, Claude Desktop, Cursor and other MCP clients use the same tools with a personal access token limited to read, write or publish and never beyond the member's role; revoke it at any time |
| **Overseas platforms** | Instagram, Facebook Pages, Threads, X, LinkedIn, TikTok, YouTube, Pinterest and Bluesky through their official APIs. An admin registers each platform's developer app once; members authorize accounts on the platform's own page (Bluesky uses an app password); the server publishes with no browser, runner or proxy. Tokens are sealed and renewed automatically |
| **Sources** | Web pages, notes and documents (PDF, DOCX, Markdown) kept with each work and used as AI context; optional web search through SearXNG or Brave |
| **Platform variants** | One variant per platform from a master work, with that platform's fields, length limits and cover cropping. Master changes are offered for comparison and never overwrite manual edits |
| **Accounts and environments** | One isolated browser profile and proxy per account, one operation per account at a time. Log in or take over through a remote view without seeing cookies. Logins are checked before scheduled publishes, and each account has a details drawer with its timeline |
| **Accounts at scale** | Filter by platform, state, tag and owner; change, pause or check many accounts at once; add accounts from a pasted table or a CSV file and export the list for a spreadsheet; paste proxies in bulk and check their exit IP |
| **Runners** | A built-in runner, plus runners on other computers added with a one-time token. Each runner keeps the browser profiles of its own accounts |
| **Safe publishing** | Frozen snapshots and idempotent requests; a schedule calendar. Jobs with an unknown outcome wait for a person instead of being retried |
| **Teams** | Workspaces and five roles (owner, admin, operator, editor, viewer); invitation links, per-account grants and an audit log |
| **Email** | Admins connect any SMTP mailbox (presets for QQ Mail, 163, Tencent Exmail, Alibaba Cloud, Gmail, Outlook); invitations go out by email, and failed or unconfirmed publishes, accounts that need a login, offline runners and new members arrive as a short digest. Everyone chooses what they get |
| **Insights** | Results per work and account, failure reasons with advice; platform metrics show as not connected rather than estimated |
| **Maintenance** | Redacted diagnostics package, backup and restore (`thingprism backup` / `restore`), automatic SQLite backup before migrations, upgrade rehearsal, read-only import from the previous app |
| **Deployment** | Docker images for linux/amd64 and linux/arm64 (SQLite or PostgreSQL) and desktop apps for macOS, Windows and Linux |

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

Open <http://127.0.0.1:8736> and create the first administrator with the setup token. The database, assets, browser profiles and the service key are kept in the `thingprism-data` volume.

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

Set `THINGPRISM_IMAGE=thingprism:local` to run your own build. The service listens on `127.0.0.1:8736`. Before you expose it to other machines, put an HTTPS reverse proxy in front ([example](docs/deployment.md)), set `THINGPRISM_BIND=0.0.0.0` and `THINGPRISM_COOKIE_SECURE=true`. If the proxy runs on the host or in another container, set `THINGPRISM_FORWARDED_ALLOW_IPS` to its address (for example the Docker gateway) so that the security log and the sign-in limits see the visitor's address instead of the proxy's.

Everyone can turn on two-step sign-in with an authenticator app under 设置 → 账号安全 (Settings → Account security), where they also see their signed-in devices and recent sign-ins. Super admins read every sign-in and user change under 设置 → 系统 → 安全日志 (Security log). Someone who lost both their phone and their recovery codes is unlocked by a super admin on the users page, or on the server with `docker compose exec thingprism thingprism users reset-mfa <email>`.

Model and search API keys are stored encrypted with a service key. Without `THINGPRISM_SECRET_KEY` (at least 16 characters) or `THINGPRISM_SECRET_KEY_FILE`, ThingPrism generates one in `/data/secret-key`; back it up with the data volume. If the key changes, administrators have to enter the API keys again.

Optional: sign in with Google or GitHub. Create an OAuth client of type "Web application" in the Google Cloud console, or an OAuth app on GitHub, with the callback URL `https://<your-host>/api/auth/oauth/google/callback` (`…/github/callback` for GitHub). Then set `THINGPRISM_PUBLIC_URL=https://<your-host>` and either `THINGPRISM_GOOGLE_CLIENT_ID` and `THINGPRISM_GOOGLE_CLIENT_SECRET`, or `THINGPRISM_GITHUB_CLIENT_ID` and `THINGPRISM_GITHUB_CLIENT_SECRET` (plus `THINGPRISM_GITHUB_URL` for GitHub Enterprise Server). These accounts never create users: an account whose verified email matches a user is linked on its first sign-in; otherwise sign in with the password and link it under 设置 → 登录方式 (Settings → Sign-in methods).

Optional: let people sign up. The first administrator is the super admin. At first-run setup, and later under 设置 → 平台管理 → 注册与登录 (Settings → Platform → Sign-up and sign-in), they choose who may sign up: nobody (admins create accounts, workspaces invite members), people with a sign-up link, or anyone, optionally after an admin approves them. Platform admins hand out sign-up links (with a use limit and an expiry) under 注册链接 (Sign-up links), approve, disable and reset users under 用户 (Users), and decide under 工作区与功能 (Workspaces and features) which modules each workspace gets and how many members and platform accounts it may have; they see who owns a workspace and how big it is, never its content. To confirm addresses with an emailed code, configure outgoing mail with `THINGPRISM_SMTP_HOST`, `THINGPRISM_SMTP_PORT` (default 587), `THINGPRISM_SMTP_SECURITY` (`starttls` by default, or `ssl`, `none`), `THINGPRISM_SMTP_USERNAME`, `THINGPRISM_SMTP_PASSWORD` and `THINGPRISM_MAIL_FROM`. This mail server only sends sign-up codes, approval notices and test mail; invitations and notifications go through the mail service each workspace sets under 设置 → 邮件服务 (Settings → Mail service). If the only super admin is locked out, run `docker compose exec thingprism thingprism users reset-password <email> --stdin` or `users set-role <email> superadmin`.

### Runners on other computers

Accounts use the server's built-in runner unless you choose another. To keep accounts' browsers on another computer, add a runner on the 执行节点 (Runners) page. It shows a one-time token and the command to start the runner there:

```bash
docker run -d --name thingprism-runner --restart unless-stopped -v thingprism-runner:/data mqttsnet/thingprism:latest thingprism runner --server https://thingprism.example.com --token tpr_...
```

The runner connects out to the server, so it can sit behind NAT. Upgrade runners together with the server: they only accept the same protocol version.

### Upgrading

```bash
docker compose -f deploy/compose/compose.yaml pull
docker compose -f deploy/compose/compose.yaml up -d
```

Migrations run when the new version starts. On SQLite the database is backed up to `/data/backups/` first; to back up the files and browser profiles as well, or on PostgreSQL, run `thingprism backup` before you upgrade (below). With `docker run`, pull the image and recreate the container on the same volume. Downgrades are not supported: if the database was migrated by a newer build or by one from another branch, the server does not start; it logs which build migrated it and where the newest backup is, then exits. Every release is tested by upgrading data from the previous release (SQLite and PostgreSQL) and from every earlier published image. See [Release and maintenance](docs/release-maintenance.md).

**Backup and restore.** `docker compose exec -T thingprism thingprism backup -o - > thingprism-backup.tar.gz` writes the database, the files, this machine's browser profiles and the generated secret key into one file while the server runs (SQLite or PostgreSQL; a backup of either restores into either). To restore into an installation without data, run `docker compose stop thingprism`, then `docker compose run --rm -T thingprism thingprism restore - < thingprism-backup.tar.gz`, then `docker compose up -d`. The file opens the stored passwords and account logins: keep it safe. See 备份与恢复 in [Release and maintenance](docs/release-maintenance.md).

ThingPrism tells super admins when a new release is out (设置 → 关于与诊断 sets how often it looks, daily by default, and whether release candidates count) and shows how to update this installation. It never updates itself. Set `THINGPRISM_UPDATE_CHECK=false` to turn the check off. Other installations:

- **Built from source** (`make image && make up`): run `make update` in the checkout. It moves to the newest release tag (`TAG=v0.0.6` for another), rebuilds the image and restarts personal mode. It stops without changing anything if the checkout has local changes or commits that are not in the release. Running without Docker, use `scripts/update-source.sh --native`. Data stays in the volume, or in `.data/` (`THINGPRISM_DATA_DIR`) for a native run.
- **Desktop app**: install the new package over the old one; the data directory is kept.
- **Remote runners**: on each runner's computer, `docker pull mqttsnet/thingprism:latest` and recreate the container with the command you added it with. The 执行节点 (Runners) page marks runners whose version differs from the server.

### Desktop app (macOS, Windows, Linux)

Download the installer for your system from the [latest release](https://github.com/mqttsnet/thingprism/releases/latest): `.dmg` for macOS (Apple silicon or Intel), `-setup.exe` or `.msi` for Windows x64, and `.deb`, `.rpm` or `.AppImage` for Linux x64 and arm64. Check a download against the release's `SHA256SUMS.txt`. The installers are not code-signed yet, so the system stops them once:

- **macOS**: drag ThingPrism into Applications and open it. When macOS says it cannot verify the app, choose **Done**, then go to **System Settings → Privacy & Security** and choose **Open Anyway** next to ThingPrism. Instead, you can run `xattr -dr com.apple.quarantine /Applications/ThingPrism.app` once in Terminal. The first start can take up to a minute while macOS checks the app.
- **Windows**: when SmartScreen warns, choose **More info → Run anyway**.
- **Linux**: the `.AppImage` needs FUSE 2 (`libfuse2t64` on Ubuntu 24.04, `libfuse2` on Ubuntu 22.04 and Debian, `fuse-libs` on Fedora) and execute permission (`chmod +x`). The `.deb` and `.rpm` install what they need.

To build the installers yourself:

```bash
pnpm install
pnpm --filter @thingprism/desktop build
```

The build bundles the server and web UI into a sidecar and produces the native installers under `apps/desktop/src-tauri/target/release/bundle/`. To build the Linux packages without a local Rust toolchain, run `make desktop-linux` (Docker). See [apps/desktop](apps/desktop/README.md).

### Mobile apps (iOS, Android)

The Docker image and the desktop app are the servers; the phone apps are only shells. They connect to your server and show the phone app it serves at `/m/`: an iOS-style app (tabs, large titles, grouped lists, light and dark) for routine work: what needs you, writing and reading works with photos from the camera, publishing to the accounts granted to you, handling posts that wait for you, checking and signing in accounts through the remote browser, AI approvals and your own settings. The rest stays on the computer. Phone browsers opening ThingPrism get the same app.

Download them from the [latest release](https://github.com/mqttsnet/thingprism/releases/latest) and connect in one of two ways:

- **Scan to connect**: on a computer, open 设置 → 个人 → 手机 App (Settings → Personal → Mobile app), pick the address the phone should use and scan the QR code with the app (or the phone's camera). The phone connects and signs in; the code works once, for ten minutes, and the phone is listed among your devices.
- **Address and password**: enter the server's address (a domain, a LAN or a Tailscale address) and sign in.

The phone must reach the server. On the desktop app, a super admin turns on 允许手机连接 (Allow phones to connect) on the same page: the server then also listens on the computer's network at port 8736 (changeable). With Docker, start the server with `THINGPRISM_BIND=0.0.0.0` on a home network. From anywhere else, use Tailscale or put Nginx with HTTPS in front; never forward the port to the internet. Examples: [Deployment and access](docs/deployment.md) (Chinese).

- **iOS**: the `.ipa` is not signed. Sign it yourself before installing, with a self-signing app on the phone, AltStore or Sideloadly with your Apple ID, or your own certificate.
- **Android** (8.0 or later): install the `.apk`; allow your browser or file manager to install apps when Android asks.

To build them yourself, see [apps/mobile](apps/mobile/README.md).

### Development

```bash
make dev       # API with hot reload + Vite at http://127.0.0.1:5173 (setup token: thingprism-dev)
make dev-mock  # the same, with stand-in platform sites to log in and publish to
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
│       ├── runner/         # the runner: browser environments, logins, publishing
│       ├── integrations/   # browser, platform adapters, proxies, models, web reading and search
│       └── migrations/     # Alembic, forward-only
├── contracts/              # OpenAPI document generated from the server
├── e2e/                    # Playwright browser tests against the Docker image
├── tools/mock-platforms/   # stand-in platform sites for development and tests
├── deploy/
│   ├── docker/             # runtime image
│   └── compose/            # personal, team and development stacks
├── docs/                   # architecture and release documents (Chinese)
└── scripts/                # version sync, image smoke test, upgrade rehearsal, brand assets
```

## Documentation

| Document | Contents |
|----------|----------|
| [Architecture](docs/architecture.md) | Deployment modes, processes, runner protocol, tech stack, local verification |
| [Release and maintenance](docs/release-maintenance.md) | Image and desktop releases, upgrades, backups, recovery |

The documents are written in Chinese. Contributor conventions are in [AGENTS.md](AGENTS.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

## Roadmap

| Milestone | Scope | Status |
|-----------|-------|--------|
| M0 Project skeleton | Monorepo, CI, migrations, OpenAPI types, first administrator, workspaces, Docker and desktop builds | Done |
| M1 Authoring | Work library, editor, drafts and revisions, assets, export | Done |
| M2 AI and sources | Model settings, outlines and drafts, rewriting, suggestions, sources | Done |
| M3 Platform variants | Platform capabilities, variants, cover cropping, preview and export per platform | Done |
| M4 Accounts and publishing | Members, accounts, environments, proxies, runners, takeover, snapshots, jobs, scheduling | Done (simulated platforms) |
| M5 Insights and 1.0 | Statistics, receipts, legacy import, diagnostics, 1.0 release | Done except the 1.0 release |
| Account operations | Batch changes, bulk proxy import, login checks, account timeline, bulk add and CSV export | Done (0.0.1) |
| AI tasks and MCP | Tool-calling agent with approvals, follow-ups, schedules and templates; MCP server with personal access tokens | Done (0.0.1) |
| Overseas platforms | Nine platforms through official APIs: developer apps, OAuth and app-password authorization, token renewal, server-side publishing | Done (stand-in APIs) |
| Next | Publishing verified with real platform accounts; the 1.0 release | Planned |

## Use and Licensing

ThingPrism is released under the [Apache License 2.0](LICENSE). You may use, modify and distribute it, including commercially, under the terms of that license.

Use ThingPrism only with accounts you own or are authorized to operate, and follow the terms of service of each platform. ThingPrism does not include fingerprint spoofing, anti-detection, captcha solving or platform scraping, and contributions that add them will not be accepted. Logins and verifications are always completed by a person.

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
