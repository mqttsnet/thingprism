<div align="center">

<a href="https://github.com/mqttsnet/thingprism">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img src="docs/images/logo.svg" alt="ThingPrism" width="360">
  </picture>
</a>

# ThingPrism Content Workbench

**Self-hosted content operations workbench: Works & Revisions · Platform Variants · Isolated Accounts · Safe Publishing**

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
[![Docs](https://img.shields.io/badge/Docs-Product%20Blueprint-2EA44F?style=for-the-badge)](docs/product-blueprint.md)

</div>

---

> [!NOTE]
> ThingPrism is in early development. Milestones M0–M2 are complete: deployment, sign-in and workspaces; the editor, revisions, assets and export; and AI assistance with sources. Platform variants arrive in M3. Do not use it for production data yet.

## About

ThingPrism is a self-hosted workbench for individuals and small teams who publish text-and-image content on several platforms.

Each piece of content is a **work**. You write and revise it, and every saved revision is kept. From that one master you derive a **variant** for each platform. Each variant is published through the platform account that owns it. Every account runs in its own browser environment behind its own proxy. A publishing job never submits the same content twice.

Writing needs no platform account, no AI model and no internet access. ThingPrism runs as a single Docker container on SQLite for one person, on PostgreSQL for a team, or as a desktop app on macOS, Windows and Linux.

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
```

One image runs every role. Personal mode and the desktop app run all roles in a single process (`thingprism all`). Team mode scales `api` and places `runner` nodes on servers or members' computers. `worker` lands with scheduled jobs and `runner` with publishing (M4). See [Architecture](docs/architecture.md).

## Core Features

| Feature | Description | Milestone |
|---------|-------------|-----------|
| **Works and revisions** | Rich text-and-image editor, an editable draft with conflict detection across windows, immutable saved revisions | M1 |
| **Assets and export** | Image library with content-addressed storage and reference protection; export to offline HTML, Markdown and plain text | M1 |
| **AI assistance** | Any OpenAI-compatible model: outlines, first drafts, rewriting a selection. Suggestions are reviewed before they become a revision | M2 |
| **Sources** | Excerpts and notes kept with each work, usable as context for AI | M2 |
| **Platform variants** | Derive one variant per platform from a master work. Master changes are offered for comparison, never written over manual edits | M3 |
| **Accounts, environments and proxies** | One isolated browser environment and proxy per account. One operation per account at a time. Members take over a session without seeing its cookies | M4 |
| **Safe publishing** | Frozen snapshots, idempotent requests. Jobs with an unknown outcome wait for a person instead of being retried | M4 |
| **Teams** | Workspaces and five roles (owner, admin, operator, editor, viewer); member management and audit log | M0 / M4 |
| **Insights** | Publishing records, receipts, failure reasons and statistics; legacy data import | M5 |
| **Deployment** | Docker (SQLite or PostgreSQL) and desktop apps for macOS, Windows and Linux | M0 |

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

### Personal mode (Docker, SQLite)

```bash
git clone https://github.com/mqttsnet/thingprism.git
cd thingprism
make image    # build thingprism:local
make up       # start deploy/compose/compose.yaml
docker compose -f deploy/compose/compose.yaml exec thingprism cat /data/setup-token
```

Open <http://127.0.0.1:8736> and create the first administrator with the setup token. Data is stored in the `thingprism-data` volume. To skip the build, leave out `make image` and run `docker compose -f deploy/compose/compose.yaml up -d`: it pulls the prebuilt [`mqttsnet/thingprism`](https://hub.docker.com/r/mqttsnet/thingprism) image (linux/amd64, linux/arm64) from Docker Hub.

### Team mode (Docker, PostgreSQL)

```bash
export THINGPRISM_DB_PASSWORD='choose-a-strong-password'
THINGPRISM_IMAGE=thingprism:local docker compose -f deploy/compose/compose.team.yaml up -d
```

The service listens on `127.0.0.1:8736`. Before you expose it to other machines, put an HTTPS reverse proxy in front, set `THINGPRISM_BIND=0.0.0.0` and `THINGPRISM_COOKIE_SECURE=true`.

Model and search API keys are stored encrypted with a service key. Without `THINGPRISM_SECRET_KEY` (at least 16 characters) or `THINGPRISM_SECRET_KEY_FILE`, ThingPrism generates one in `/data/secret-key`; back it up with the data volume. If the key changes, administrators have to enter the API keys again.

Optional: sign in with Google or GitHub. Create an OAuth client of type "Web application" in the Google Cloud console, or an OAuth app on GitHub, with the callback URL `https://<your-host>/api/auth/oauth/google/callback` (`…/github/callback` for GitHub). Then set `THINGPRISM_PUBLIC_URL=https://<your-host>` and either `THINGPRISM_GOOGLE_CLIENT_ID` and `THINGPRISM_GOOGLE_CLIENT_SECRET`, or `THINGPRISM_GITHUB_CLIENT_ID` and `THINGPRISM_GITHUB_CLIENT_SECRET` (plus `THINGPRISM_GITHUB_URL` for GitHub Enterprise Server). These accounts never create users: an account whose verified email matches a user is linked on its first sign-in; otherwise sign in with the password and link it under 账号与登录 (Account and sign-in).

Optional: let people sign up with an email code. Configure outgoing mail with `THINGPRISM_SMTP_HOST`, `THINGPRISM_SMTP_PORT` (default 587), `THINGPRISM_SMTP_SECURITY` (`starttls` by default, or `ssl`, `none`), `THINGPRISM_SMTP_USERNAME`, `THINGPRISM_SMTP_PASSWORD` and `THINGPRISM_MAIL_FROM`. The first administrator is the super admin. Under 系统管理 → 注册与登录 (System → Sign-up and sign-in) they send a test email, open registration and can limit it to some email domains; each new user gets a workspace of their own. Under 系统管理 → 用户 (Users) the super admin creates and disables users, resets passwords and grants super admin.

### Desktop app (macOS, Windows, Linux)

```bash
pnpm install
pnpm --filter @thingprism/desktop build
```

The build bundles the server and web UI into a sidecar and produces the native installers under `apps/desktop/src-tauri/target/release/bundle/`. To build the Linux packages without a local Rust toolchain, run `make desktop-linux` (Docker). Desktop builds are not code-signed yet. See [apps/desktop](apps/desktop/README.md).

### Development

```bash
make dev      # API with hot reload + Vite at http://127.0.0.1:5173 (setup token: thingprism-dev)
make check    # format, lint, types, unit tests, OpenAPI contract, version sync
make test-pg  # backend tests on PostgreSQL
make image && make smoke && make e2e   # image smoke test, then browser tests on SQLite and PostgreSQL
```

Run `make help` for every target.

## Project Structure

```
thingprism/
├── apps/
│   ├── web/                # Web UI (Vue 3, Naive UI); src/features/<name>/ holds one product area
│   └── desktop/            # Desktop shell (Tauri 2) that runs the server as a sidecar
├── server/
│   └── src/thingprism/
│       ├── core/           # config, database, IDs, errors, security, migrations
│       ├── modules/        # one package per domain: api, service, models, schemas
│       └── migrations/     # Alembic, forward-only
├── contracts/              # OpenAPI document generated from the server
├── e2e/                    # Playwright browser tests against the Docker image
├── deploy/
│   ├── docker/             # runtime image
│   └── compose/            # personal, team and development stacks
├── docs/                   # product and engineering documents (Chinese)
└── scripts/                # version sync, image smoke test, brand assets
```

## Documentation

| Document | Contents |
|----------|----------|
| [Product blueprint](docs/product-blueprint.md) | Scope, domain model, repository layout, milestones |
| [Architecture](docs/architecture.md) | Deployment modes, processes, tech stack, local verification |
| [Release and maintenance](docs/release-maintenance.md) | Image and desktop releases, upgrades, recovery |
| [Design review](docs/design-review.md) | Decisions and the reasons behind them |
| [Development handoff](docs/claude-handoff.md) | Milestone tasks and acceptance criteria |

The documents are written in Chinese. Contributor conventions are in [AGENTS.md](AGENTS.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

## Roadmap

| Milestone | Scope | Status |
|-----------|-------|--------|
| M0 Project skeleton | Monorepo, CI, migrations, OpenAPI types, first administrator, workspaces, Docker and desktop builds | Done |
| M1 Authoring | Work library, editor, drafts and revisions, assets, export | Done |
| M2 AI and sources | Model settings, outlines and drafts, rewriting, suggestions, sources | Done |
| M3 Platform variants | Platform capabilities, variants, cover cropping, preview and export per platform | Next |
| M4 Accounts and publishing | Members, accounts, environments, proxies, runners, takeover, snapshots, jobs, scheduling | Planned |
| M5 Insights and 1.0 | Statistics, receipts, legacy import, diagnostics, 1.0 release | Planned |

Details and acceptance criteria are in the [product blueprint](docs/product-blueprint.md#5-分期与验收).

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
