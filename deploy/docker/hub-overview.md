# ThingPrism

<img src="https://raw.githubusercontent.com/mqttsnet/thingprism/main/docs/images/logo.svg" alt="ThingPrism" width="320">

[![GitHub](https://img.shields.io/badge/GitHub-mqttsnet%2Fthingprism-181717?style=flat-square&logo=github)](https://github.com/mqttsnet/thingprism) ![Docker Pulls](https://img.shields.io/docker/pulls/mqttsnet/thingprism?style=flat-square&logo=docker&logoColor=white) ![Image Size](https://img.shields.io/docker/image-size/mqttsnet/thingprism/latest?style=flat-square&logo=docker&logoColor=white) ![Platforms](https://img.shields.io/badge/platform-linux%2Famd64%20%7C%20linux%2Farm64-2496ED?style=flat-square&logo=linux&logoColor=white) [![License](https://img.shields.io/badge/License-Apache%202.0-blue?style=flat-square)](https://github.com/mqttsnet/thingprism/blob/main/LICENSE)

One place for all your AI accounts: see every quota, let account pools pick the right one, give each account its own proxy and space, open several windows at once, and offer one gateway to your other apps. Subscriptions of OpenAI (Codex) and Claude (Claude Code), the websites of many vendors, and API keys of many vendors and compatible APIs.

**This image is the server**: the gateway, API keys and the team, and the computers people connect to it. It contains none of the official tools, so accounts of Codex and Claude Code live on the computers of the people: install the [desktop app](https://github.com/mqttsnet/thingprism/releases/latest) there and connect it under **Settings → Computers → Connect a computer**. For the accounts on your own computer alone, the desktop app is all you need.

Signing in is always done by the official programs and websites. ThingPrism does not copy sign-ins between computers and does not record conversations.

一个地方管好所有 AI 账号：额度一眼看清、号池自动选号、每个账号独立代理和空间、同时开多个窗口，再用一个网关接给其他应用。[中文说明见下方](#中文说明)。

> 0.1 replaces the content publishing platform of 0.0.x. Upgrading keeps users, workspaces and mail settings and removes the old content, after a backup of the database; to stay with the old product, pin `0.0.9`. 0.1 取代 0.0.x 的内容发布平台：升级保留用户、工作区和邮件设置，备份数据库后清除原来的内容；想继续用原来的产品，请固定 `0.0.9`。

- Source code and documentation: <https://github.com/mqttsnet/thingprism>
- Issues: <https://github.com/mqttsnet/thingprism/issues>
- License: Apache-2.0

## Tags

| Tag | What it is |
| --- | --- |
| `0.1.0` | Version 0.1.0; a published version is never rebuilt |
| `0.1` | The newest 0.1.x |
| `latest` | The newest release |

Every tag is built for `linux/amd64` and `linux/arm64`. To keep exactly one build, pin a version or its digest (`mqttsnet/thingprism@sha256:…`). `docker inspect` shows the source commit in `THINGPRISM_COMMIT`.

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

The service listens on `127.0.0.1:8736`. To reach it from other machines, put an HTTPS reverse proxy in front and set `THINGPRISM_BIND=0.0.0.0` and `THINGPRISM_COOKIE_SECURE=true`. The proxy has to append the visitor's address to `X-Forwarded-For`, and `THINGPRISM_FORWARDED_ALLOW_IPS` has to name the proxy.

## Sign-in and registration

The first administrator is the super admin; under **Settings** they manage every user and decide whether people may sign up. Optional, set by whoever deploys:

- **Google or GitHub sign-in**: register `https://<your address>/api/auth/oauth/google/callback` (or `…/github/callback`) with the provider, then set `THINGPRISM_PUBLIC_URL` and the client ID and secret. An account whose verified email matches a user signs in as that user; others link it under **My account → Other ways to sign in**. These accounts never create users.
- **Sign-up with an email code**: set `THINGPRISM_SMTP_*` and `THINGPRISM_MAIL_FROM`, then open registration (optionally for some email domains only). Each new user gets a workspace of their own. This mail server only sends sign-up codes; invitations and notifications use the mail service each workspace sets in its settings.

## Reference

| | |
| --- | --- |
| Port | `8736` (web UI and API; health check at `/api/health`) |
| Volume | `/data`: SQLite database, account directories, service key, logs, backups |
| User | runs as the non-root user `thingprism` |
| Commands | `thingprism all` (default), `thingprism backup`, `thingprism restore`, `thingprism users`, `thingprism migrate` |

| Variable | Default | Purpose |
| --- | --- | --- |
| `THINGPRISM_DATABASE_URL` | SQLite in `/data` | `postgresql+psycopg://user:password@host:5432/thingprism` for team mode |
| `THINGPRISM_SECRET_KEY` | generated into `/data/secret-key` | Encrypts stored API keys, proxy and mail passwords; at least 16 characters, keep it stable |
| `THINGPRISM_SECRET_KEY_FILE` | | A file holding the secret key, for example a Docker secret |
| `THINGPRISM_COOKIE_SECURE` | `false` | Set `true` when served over HTTPS |
| `THINGPRISM_FORWARDED_ALLOW_IPS` | `127.0.0.1` | Proxy addresses trusted for `X-Forwarded-For`; set it to your reverse proxy, so that the security log, the sign-in limits and the gateway know where a request comes from |
| `THINGPRISM_ALLOW_PRIVATE_ADDRESSES` | `true` (`false` in `compose.team.yaml`) | Whether addresses that members enter (model services, MCP servers, proxies) may be in the server's own network |
| `THINGPRISM_PROXY_CHECK_URL` | `https://ipinfo.io/json` | Service that is asked through a proxy where it leads |
| `THINGPRISM_UPDATE_CHECK` | `true` | Look for new releases on GitHub |
| `THINGPRISM_SETUP_TOKEN` | generated into `/data/setup-token` | Token for creating the first administrator |
| `THINGPRISM_EMBEDDED_RUNNER` | `true` | Start official tools on the computer the server runs on |
| `THINGPRISM_NOTIFY_DELAY_SECONDS` | `120` | How long a member's email notifications wait before going out together in one message |
| `THINGPRISM_PUBLIC_URL` | taken from each request | Address people open ThingPrism at; the Google and GitHub callbacks are built from it |
| `THINGPRISM_GOOGLE_CLIENT_ID`, `THINGPRISM_GOOGLE_CLIENT_SECRET` | | Offer "使用 Google 登录" |
| `THINGPRISM_GITHUB_CLIENT_ID`, `THINGPRISM_GITHUB_CLIENT_SECRET` | | Offer "使用 GitHub 登录"; `THINGPRISM_GITHUB_URL` for GitHub Enterprise Server |
| `THINGPRISM_SMTP_HOST`, `_PORT`, `_SECURITY`, `_USERNAME`, `_PASSWORD` | port `587`, `starttls` | Mail server for sign-up codes; needed before registration can open |
| `THINGPRISM_MAIL_FROM` | `THINGPRISM_SMTP_USERNAME` | Sender of sign-up codes, e.g. `ThingPrism <noreply@example.com>` |

## Upgrading

Pull the new image and recreate the container on the same volume. Migrations run when the new version starts; a backup is written to `/data/backups/` first, on SQLite always and on PostgreSQL when it comes from 0.0.x; for later upgrades on PostgreSQL take a `pg_dump` yourself. Back up `/data` (including `secret-key`) together with the database. Coming from 0.0.x, users, workspaces, members, invitations and mail settings stay; works, files, platform accounts and model settings are removed. With the backup an installation can go back to 0.0.9. Downgrades are not supported: a database migrated by a newer build is refused with a message that names that build and the newest backup.

## Use

Use ThingPrism only with accounts you own or are authorized to operate, and follow each vendor's terms. It does not include fingerprint spoofing, anti-detection, captcha solving or scraping.

## 中文说明

ThingPrism 是可自托管的 AI 账号中枢：在一个地方看清所有 AI 账号的额度，让号池自动选号，给每个账号配独立的代理和空间，同时开多个窗口，再用一个网关接给其他应用。支持 OpenAI（Codex）和 Claude（Claude Code）的订阅账号，以及各家和兼容接口的 API Key。

**这个镜像是服务器**：网关、API Key 和团队，以及大家连接上来的电脑。镜像里不带任何官方工具，Codex 和 Claude Code 的账号留在各人自己的电脑上：在那里安装[桌面版](https://github.com/mqttsnet/thingprism/releases/latest)，再用「设置 → 电脑 → 连接电脑」连上来。只管理自己电脑上的账号，装桌面版就够了。

登录始终在官方程序和官方网站里完成，不在电脑之间复制登录信息，也不记录对话内容。

**标签**：`0.1.0`（发布后不再重新构建）、`0.1`（最新的 0.1.x）、`latest`，都支持 `linux/amd64` 和 `linux/arm64`。

**个人模式（SQLite）**：

```bash
docker run -d --name thingprism --restart unless-stopped -p 127.0.0.1:8736:8736 -v thingprism-data:/data mqttsnet/thingprism:latest
docker exec thingprism cat /data/setup-token
```

打开 <http://127.0.0.1:8736>，用初始化令牌创建第一个管理员。

**团队模式（PostgreSQL）**：使用仓库中的 [`compose.team.yaml`](https://github.com/mqttsnet/thingprism/blob/main/deploy/compose/compose.team.yaml)，设置 `THINGPRISM_DB_PASSWORD` 后 `docker compose up -d`。对外提供服务时，在前面部署 HTTPS 反向代理，并设置 `THINGPRISM_BIND=0.0.0.0` 和 `THINGPRISM_COOKIE_SECURE=true`。

**登录与注册**：第一个管理员是超级管理员，在「设置」里管理所有用户、决定是否开放注册。以下由部署方选择开启：Google、GitHub 登录（在对应平台登记回调地址 `https://<你的地址>/api/auth/oauth/google/callback` 或 `…/github/callback`，再设置 `THINGPRISM_PUBLIC_URL` 和客户端 ID、密钥；已验证邮箱与用户一致时直接登录，其余在「我的账户 → 第三方登录」绑定，第三方账号不会自动创建用户）；邮箱验证码注册（设置 `THINGPRISM_SMTP_*` 和 `THINGPRISM_MAIL_FROM` 后开放，可限定邮箱域名，新用户得到自己的工作区；这个发信服务只发注册验证码，邀请和通知走各工作区在设置里配置的邮箱）。

**数据与升级**：所有数据在 `/data` 卷（数据库、账号目录、服务密钥、日志、备份）。升级时拉取新镜像、用同一个卷重建容器；迁移前自动备份到 `/data/backups/`：SQLite 每次都备份，PostgreSQL 在从 0.0.x 升级时备份，以后的升级请自己先用 `pg_dump` 备份。从 0.0.x 升级会保留用户、工作区、成员、邀请和邮件设置，清除作品、素材、平台账号和模型配置；用备份可以回到 0.0.9。不支持降级：被更新版本迁移过的数据库，旧镜像会拒绝启动，并说明是哪个版本迁移的、最新备份在哪。

**使用边界**：只用于你拥有或获授权使用的账号，遵守各厂商条款。不提供指纹伪装、反检测、验证码破解或采集。

完整文档（中文）：<https://github.com/mqttsnet/thingprism/blob/main/README.zh-CN.md>
