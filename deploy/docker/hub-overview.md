# ThingPrism

<img src="https://raw.githubusercontent.com/mqttsnet/thingprism/main/docs/images/logo.svg" alt="ThingPrism" width="320">

[![GitHub](https://img.shields.io/badge/GitHub-mqttsnet%2Fthingprism-181717?style=flat-square&logo=github)](https://github.com/mqttsnet/thingprism) ![Docker Pulls](https://img.shields.io/docker/pulls/mqttsnet/thingprism?style=flat-square&logo=docker&logoColor=white) ![Image Size](https://img.shields.io/docker/image-size/mqttsnet/thingprism/latest?style=flat-square&logo=docker&logoColor=white) ![Platforms](https://img.shields.io/badge/platform-linux%2Famd64%20%7C%20linux%2Farm64-2496ED?style=flat-square&logo=linux&logoColor=white) [![License](https://img.shields.io/badge/License-Apache%202.0-blue?style=flat-square)](https://github.com/mqttsnet/thingprism/blob/main/LICENSE)

One place for all your AI accounts: see every quota, let account pools pick the right one, give each account its own proxy and space, open several windows at once, and offer one gateway to your other apps. OpenAI, Claude, Google, Grok, Muse, Doubao, Cursor and compatible APIs.

Signing in is always done by the official programs and sites. ThingPrism does not copy sign-ins between computers and does not record conversations.

一个地方管好所有 AI 账号：额度一眼看清、号池自动选号、每个账号独立代理和空间、同时开多个窗口，再用一个网关接给其他应用。[中文说明见下方](#中文说明)。

> 0.1 replaces the content publishing platform of 0.0.x and does not migrate its content. 0.1 取代 0.0.x 的内容发布平台，不迁移原来的内容。

- Source code and documentation: <https://github.com/mqttsnet/thingprism>
- Issues: <https://github.com/mqttsnet/thingprism/issues>
- License: Apache-2.0

## Tags

| Tag | What it is |
| --- | --- |
| `0.0.1` | Version 0.0.1 |
| `0.0` | The newest 0.0.x |
| `latest` | The newest release |

Every tag is built for `linux/amd64` and `linux/arm64` and includes Chromium for the built-in runner. While the version is 0.0.x, tags are rebuilt as fixes land; to keep exactly one build, pin its digest (`mqttsnet/thingprism@sha256:…`). `docker inspect` shows the source commit in `THINGPRISM_COMMIT`.

## Quick start (one person, SQLite)

```bash
docker run -d --name thingprism --restart unless-stopped -p 127.0.0.1:8736:8736 -v thingprism-data:/data mqttsnet/thingprism:latest
docker exec thingprism cat /data/setup-token
```

Open <http://127.0.0.1:8736> and create the first administrator with the setup token.

## Team mode (PostgreSQL)

Use [`compose.team.yaml`](https://github.com/mqttsnet/thingprism/blob/main/deploy/compose/compose.team.yaml):

```bash
export THINGPRISM_DB_PASSWORD='choose-a-strong-password'
docker compose -f compose.team.yaml up -d
```

The service listens on `127.0.0.1:8736`. To reach it from other machines, put an HTTPS reverse proxy in front and set `THINGPRISM_BIND=0.0.0.0` and `THINGPRISM_COOKIE_SECURE=true`.

## Runners on other computers

Accounts use the built-in runner unless you choose another. To keep accounts' browsers on another computer, add a runner on the 执行节点 (Runners) page; it shows a one-time token and this command:

```bash
docker run -d --name thingprism-runner --restart unless-stopped -v thingprism-runner:/data mqttsnet/thingprism:latest thingprism runner --server https://thingprism.example.com --token tpr_...
```

The runner connects out to the server, so it can sit behind NAT. Upgrade runners together with the server: they only accept the same protocol version.

## Sign-in and registration

The first administrator is the super admin; under **Settings → System** they manage every user and decide whether people may sign up. Optional, set by whoever deploys:

- **Google or GitHub sign-in**: register `https://<your address>/api/auth/oauth/google/callback` (or `…/github/callback`) with the provider, then set `THINGPRISM_PUBLIC_URL` and the client ID and secret. An account whose verified email matches a user signs in as that user; others link it under **Settings → 登录方式 (Sign-in methods)**. These accounts never create users.
- **Sign-up with an email code**: set `THINGPRISM_SMTP_*` and `THINGPRISM_MAIL_FROM`, then open registration (optionally for some email domains only). Each new user gets a workspace of their own. This mail server only sends sign-up codes; invitations and notifications use the mail service each workspace sets in its settings.

## Reference

| | |
| --- | --- |
| Port | `8736` (web UI and API; health check at `/api/health`) |
| Volume | `/data`: SQLite database, assets, browser profiles, service key, backups |
| User | runs as the non-root user `thingprism` |
| Commands | `thingprism all` (default), `thingprism runner`, `thingprism migrate`, `thingprism import-legacy` |

| Variable | Default | Purpose |
| --- | --- | --- |
| `THINGPRISM_DATABASE_URL` | SQLite in `/data` | `postgresql+psycopg://user:password@host:5432/thingprism` for team mode |
| `THINGPRISM_SECRET_KEY` | generated into `/data/secret-key` | Encrypts stored API keys, developer app secrets and account authorizations; at least 16 characters, keep it stable |
| `THINGPRISM_SECRET_KEY_FILE` | | A file holding the secret key, for example a Docker secret |
| `THINGPRISM_COOKIE_SECURE` | `false` | Set `true` when served over HTTPS |
| `THINGPRISM_FORWARDED_ALLOW_IPS` | `127.0.0.1` | Proxy addresses trusted for `X-Forwarded-For`; set it to your reverse proxy so the security log records visitors' addresses |
| `THINGPRISM_SETUP_TOKEN` | generated into `/data/setup-token` | Token for creating the first administrator |
| `THINGPRISM_EMBEDDED_RUNNER` | `true` | Run the built-in runner in the server process |
| `THINGPRISM_RUNNER_MAX_BROWSERS` | `3` | Browser environments a runner keeps open at once |
| `THINGPRISM_LOGIN_CHECK_LEAD_HOURS` | `2` | Check logins of accounts with a post scheduled this soon; `0` turns it off |
| `THINGPRISM_NOTIFY_DELAY_SECONDS` | `120` | How long a member's email notifications wait before going out together in one message |
| `THINGPRISM_MAX_UPLOAD_MB` | `512` | Largest single asset upload |
| `THINGPRISM_PUBLIC_URL` | taken from each request | Address people open ThingPrism at; the Google and GitHub callbacks are built from it |
| `THINGPRISM_GOOGLE_CLIENT_ID`, `THINGPRISM_GOOGLE_CLIENT_SECRET` | | Offer "使用 Google 登录" |
| `THINGPRISM_GITHUB_CLIENT_ID`, `THINGPRISM_GITHUB_CLIENT_SECRET` | | Offer "使用 GitHub 登录"; `THINGPRISM_GITHUB_URL` for GitHub Enterprise Server |
| `THINGPRISM_SMTP_HOST`, `_PORT`, `_SECURITY`, `_USERNAME`, `_PASSWORD` | port `587`, `starttls` | Mail server for sign-up codes; needed before registration can open |
| `THINGPRISM_MAIL_FROM` | `THINGPRISM_SMTP_USERNAME` | Sender of sign-up codes, e.g. `ThingPrism <noreply@example.com>` |

Overseas platforms send the browser back to `https://<your address>/api/channels/callback` after authorizing, and Instagram, Threads and TikTok photo posts download pictures from your server: serve ThingPrism at a public HTTPS address and enter it in **Settings → 海外平台**.

## Upgrading

Pull the new image and recreate the container on the same volume. Migrations run when the new version starts; on SQLite a backup is written to `/data/backups/` first, on PostgreSQL take a `pg_dump` before you upgrade. Back up `/data` (including `secret-key`) together with the database. A database from the earlier 0.0.1 build that only added Google/GitHub sign-in is recognised and upgraded too. Downgrades are not supported: a database migrated by a newer build is refused with a message that names that build and the newest backup.

## Use

Use ThingPrism only with accounts you own or are authorized to operate, and follow each platform's terms. It does not include fingerprint spoofing, anti-detection, captcha solving or platform scraping.

## 中文说明

ThingPrism 是可自托管的 AI 账号中枢：在一个地方看清所有 AI 账号的额度，让号池自动选号，给每个账号配独立的代理和空间，同时开多个窗口，再用一个网关接给其他应用。支持 OpenAI、Claude、Google、Grok、Muse、豆包、Cursor 和兼容的 API。

登录始终由官方程序和官方网站完成，不在电脑之间复制登录信息，也不记录对话内容。

**标签**：`0.0.1`、`0.0`（最新的 0.0.x）、`latest`，都支持 `linux/amd64` 和 `linux/arm64`，内置 Chromium。0.0.x 期间标签会随修复重新构建，需要固定版本请使用 digest。

**个人模式（SQLite）**：

```bash
docker run -d --name thingprism --restart unless-stopped -p 127.0.0.1:8736:8736 -v thingprism-data:/data mqttsnet/thingprism:latest
docker exec thingprism cat /data/setup-token
```

打开 <http://127.0.0.1:8736>，用初始化令牌创建第一个管理员。

**团队模式（PostgreSQL）**：使用仓库中的 [`compose.team.yaml`](https://github.com/mqttsnet/thingprism/blob/main/deploy/compose/compose.team.yaml)，设置 `THINGPRISM_DB_PASSWORD` 后 `docker compose up -d`。对外提供服务时，在前面部署 HTTPS 反向代理，并设置 `THINGPRISM_BIND=0.0.0.0` 和 `THINGPRISM_COOKIE_SECURE=true`。

**其他电脑上的执行节点**：在「执行节点」页面添加节点，页面会给出一次性 Token 和 `docker run … thingprism runner --server … --token …` 命令。执行节点主动连接服务端，可以位于 NAT 之后，要和服务端一起升级。

**登录与注册**：第一个管理员是超级管理员，在「设置 → 系统」里管理所有用户、决定是否开放注册。以下由部署方选择开启：Google、GitHub 登录（在对应平台登记回调地址 `https://<你的地址>/api/auth/oauth/google/callback` 或 `…/github/callback`，再设置 `THINGPRISM_PUBLIC_URL` 和客户端 ID、密钥；已验证邮箱与用户一致时直接登录，其余在「设置 → 登录方式」绑定，第三方账号不会自动创建用户）；邮箱验证码注册（设置 `THINGPRISM_SMTP_*` 和 `THINGPRISM_MAIL_FROM` 后开放，可限定邮箱域名，新用户得到自己的工作区；这个发信服务只发注册验证码，邀请和通知走各工作区在设置里配置的邮箱）。

**数据与升级**：所有数据在 `/data` 卷（数据库、素材、浏览器资料、服务密钥、备份）。升级时拉取新镜像、用同一个卷重建容器；SQLite 会在迁移前自动备份到 `/data/backups/`，PostgreSQL 请先用 `pg_dump` 备份。之前只带了 Google、GitHub 登录的那版 0.0.1 建的数据库也能直接升级。不支持降级：被更新版本迁移过的数据库，旧镜像会拒绝启动，并说明是哪个版本迁移的、最新备份在哪。

**使用边界**：只用于你拥有或获授权运营的账号，遵守各平台条款。不提供指纹伪装、反检测、验证码破解或平台采集。

完整文档（中文）：<https://github.com/mqttsnet/thingprism/blob/main/README.zh-CN.md>
