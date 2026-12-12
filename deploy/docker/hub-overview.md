# ThingPrism

<img src="https://raw.githubusercontent.com/mqttsnet/thingprism/main/docs/images/logo.svg" alt="ThingPrism" width="320">

[![GitHub](https://img.shields.io/badge/GitHub-mqttsnet%2Fthingprism-181717?style=flat-square&logo=github)](https://github.com/mqttsnet/thingprism) ![Docker Pulls](https://img.shields.io/docker/pulls/mqttsnet/thingprism?style=flat-square&logo=docker&logoColor=white) ![Image Size](https://img.shields.io/docker/image-size/mqttsnet/thingprism/latest?style=flat-square&logo=docker&logoColor=white) ![Platforms](https://img.shields.io/badge/platform-linux%2Famd64%20%7C%20linux%2Farm64-2496ED?style=flat-square&logo=linux&logoColor=white) [![License](https://img.shields.io/badge/License-Apache%202.0-blue?style=flat-square)](https://github.com/mqttsnet/thingprism/blob/main/LICENSE)

Self-hosted content operations workbench for individuals and small teams who publish text-and-image content on several platforms. Write a **work** once, derive a **variant** for each platform, and publish it through **platform accounts** that each have their own browser environment and proxy. Logins and verifications are always completed by a person, and a publishing job never submits the same content twice.

Instagram, Facebook Pages, Threads, X, LinkedIn, TikTok, YouTube, Pinterest and Bluesky are published by the server through their official APIs: an admin registers each platform's developer app once, and members authorize their accounts on the platform's own page.

An AI agent does routine work with the same tools, from the morning check to scheduling a post, and always asks before it publishes. A built-in MCP server lets Claude Code, Claude Desktop, Cursor and other clients use those tools with a personal access token.

**Supported platforms 支持的平台**

![Xiaohongshu](https://img.shields.io/badge/%E5%B0%8F%E7%BA%A2%E4%B9%A6-FF2442?style=for-the-badge&logo=xiaohongshu&logoColor=white) ![Douyin](https://img.shields.io/badge/%E6%8A%96%E9%9F%B3-000000?style=for-the-badge&logo=tiktok&logoColor=white) ![Kuaishou](https://img.shields.io/badge/%E5%BF%AB%E6%89%8B-FF4906?style=for-the-badge&logo=kuaishou&logoColor=white) ![Xianyu](https://img.shields.io/badge/%E9%97%B2%E9%B1%BC-FFE60F?style=for-the-badge)

**Overseas platforms 海外平台** (official APIs 官方接口)

![Instagram](https://img.shields.io/badge/Instagram-E4405F?style=for-the-badge&logo=instagram&logoColor=white) ![Facebook](https://img.shields.io/badge/Facebook-0866FF?style=for-the-badge&logo=facebook&logoColor=white) ![Threads](https://img.shields.io/badge/Threads-000000?style=for-the-badge&logo=threads&logoColor=white) ![X](https://img.shields.io/badge/X-000000?style=for-the-badge&logo=x&logoColor=white) ![LinkedIn](https://img.shields.io/badge/LinkedIn-0A66C2?style=for-the-badge&logo=linkedin&logoColor=white) ![TikTok](https://img.shields.io/badge/TikTok-000000?style=for-the-badge&logo=tiktok&logoColor=white) ![YouTube](https://img.shields.io/badge/YouTube-FF0000?style=for-the-badge&logo=youtube&logoColor=white) ![Pinterest](https://img.shields.io/badge/Pinterest-BD081C?style=for-the-badge&logo=pinterest&logoColor=white) ![Bluesky](https://img.shields.io/badge/Bluesky-0285FF?style=for-the-badge&logo=bluesky&logoColor=white)

可自托管的内容运营工作台：作品与修订、平台稿、账号独立环境、安全发布、海外平台官方接口、AI 任务与 MCP。[中文说明见下方](#中文说明)。

> **0.0.1 is a preview.** Publishing to Xiaohongshu, Douyin, Kuaishou and Xianyu is tested against simulated platform pages, not yet against real platform accounts. The overseas platforms are tested against stand-in APIs only, not yet against the real platforms. Keep backups and do not rely on it for production data yet.

- Source code and documentation: <https://github.com/mqttsnet/thingprism>
- Issues: <https://github.com/mqttsnet/thingprism/issues>
- License: Apache-2.0

![The ThingPrism workbench](https://raw.githubusercontent.com/mqttsnet/thingprism/main/docs/images/screenshots/workbench.png)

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

ThingPrism 是可自托管的内容运营工作台，面向在多个平台发布图文的个人和小团队：一份**作品**撰写和修订，为每个平台派生**平台稿**，由**平台账号**发出；每个账号有自己的浏览器环境和代理，登录和验证始终由人完成，同一份内容不会被重复提交。

**海外平台**：Instagram、Facebook 主页、Threads、X、LinkedIn、TikTok、YouTube、Pinterest、Bluesky 由服务端通过官方接口发布。管理员在「设置 → 海外平台」接入一次各平台的开发者应用并填写对外访问地址（建议 https），成员在平台自己的页面上授权账号（Bluesky 用应用密码），不需要浏览器、执行节点和代理。

**AI 任务与 MCP**：一句话交代一件事，AI 用同一套功能去做（巡检、写稿、生成平台稿、检查登录、排期发布），发布前一定先问你；可以定时运行。内置 MCP 服务，Claude Code、Claude Desktop、Cursor 等客户端用个人访问令牌连接，权限不超过本人角色。

> **0.0.1 是预览版。** 小红书、抖音、快手、闲鱼的发布在模拟平台页面上验证过，还没有用真实平台账号验证。海外平台的官方接口只在模拟接口上验证过，还没有对接真实平台验证。请做好备份，暂不要用于生产数据。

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
