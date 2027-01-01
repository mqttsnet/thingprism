<div align="center">

<a href="https://github.com/mqttsnet/thingprism">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img src="docs/images/logo.svg" alt="ThingPrism" width="360">
  </picture>
</a>

# ThingPrism

**一个地方管好所有 AI 账号：额度一眼看清、号池自动选号、每个账号独立代理、同时开多个窗口，再用一个网关接给其他应用**

[English](README.md) | 简体中文 | [日本語](README.ja.md) | [한국어](README.ko.md)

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

[![Website](https://img.shields.io/badge/官网-mqttsnet.com-FB9678?style=for-the-badge)](https://mqttsnet.com)
[![GitHub](https://img.shields.io/badge/GitHub-mqttsnet/thingprism-181717?style=for-the-badge&logo=github)](https://github.com/mqttsnet/thingprism)
[![Docs](https://img.shields.io/badge/文档-架构-2EA44F?style=for-the-badge)](docs/architecture.md)

</div>

---

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/overview-dark.png">
  <img src="docs/images/overview-light.png" alt="总览：现在哪个工具在用哪个账号，每份额度还剩多少。图中是演示数据。">
</picture>

<sub>总览：现在哪个工具在用哪个账号，每份额度还剩多少。图中是演示数据。</sub>

## 平台简介

棱镜把一束光分成许多颜色。ThingPrism 是许多 AI 账号的同一个入口：OpenAI 和 Claude 的订阅账号，以及各家和任何兼容接口的 API Key。

每个账号只加一次。在这里看清每份额度还剩多少，让号池挑出合适的账号，给每个账号配自己的代理和独立空间，换号之后接着原来的对话继续。数据都留在你自己的电脑上，团队也可以共用一台服务器。

账号有三种用法：

| | 工作 | 对话 | 网关 |
|---|---|---|---|
| 做什么 | 让 AI 在电脑上干活：写代码、做文档、处理文件 | 提问和聊天，和在官网上一样 | 把 AI 接给你的其他应用 |
| 怎么用 | 打开厂商自己的命令行，Codex 也可以用桌面版 | 打开厂商自己的网站，每个账号一份独立空间 | 一个地址和一把密钥，兼容 OpenAI、Anthropic 和 Gemini 协议 |
| 支持 | Codex、Claude Code、Kimi Code、Grok Build、OpenCode、GitHub Copilot、Antigravity（反重力） | ChatGPT、Claude、Gemini、Copilot、Grok、Perplexity、豆包、千问、Kimi、DeepSeek 等 | OpenAI、Claude、Google、Grok、DeepSeek、千问、Kimi、智谱、豆包、MiniMax、Mistral、OpenRouter、Ollama 和其他兼容接口的 API Key |

登录始终在官方程序和官方网站里完成。ThingPrism 不在电脑之间复制登录信息（你可以把自己的登录搬到自己的另一台电脑），也不记录你聊了什么。

**用桌面版还是 Docker？** 官方工具和官方网站要在有屏幕的电脑上用，管理自己的账号请装[桌面版](#桌面应用macoswindowslinux)。Docker 版是服务器：网关、API Key 和团队，以及[连接上来的电脑](#连接自己的电脑)，镜像里不带任何官方工具。

## 系统架构

```mermaid
flowchart LR
  subgraph C["客户端"]
    WEB["Web 界面<br/>Vue 3"]
    DESK["桌面应用<br/>macOS · Windows · Linux"]
  end
  APPS(["你的其他应用"])
  subgraph Server["ThingPrism 服务 · Python"]
    API["api<br/>账号、号池、代理"]
    WORKER["worker<br/>额度与任务"]
    RUNNER["runner<br/>启动官方工具"]
    GW["网关<br/>OpenAI、Anthropic 与 Gemini 协议"]
  end
  DB[("SQLite / PostgreSQL")]
  WEB --> API
  DESK --> API
  API --> DB
  WORKER --> DB
  RUNNER --> API
  RUNNER --> TOOLS(["官方工具"])
  TOOLS -- 账号绑定的代理 --> AI(["AI 厂商"])
  APPS --> GW
  GW -- API Key --> AI
```

所有角色使用同一个镜像。默认的 `thingprism all` 在一个进程里提供 API 和 Web 界面，并负责服务所在的这台电脑；个人模式、团队模式和桌面应用都用它启动。桌面应用也可以同时为一台服务器工作：它主动连过去，在自己的电脑上启动官方工具。详见[架构](docs/architecture.md)。

## 核心特性

| 特性 | 说明 |
|------|------|
| **账号** | 按厂商归类，额度、重置时间、套餐、标签和状态都在一个列表里。厂商支持什么登录方式就提供什么：浏览器、复制链接、设备码、API Key，或者直接用这台电脑上已有的登录 |
| **号池** | 把你自己的几个账号放在一起。四种选号方式，额度快用完前提前换，出错后自动冷却，每次选了谁、为什么都看得到 |
| **工作** | 同一个工具同时开几个窗口，各用各的账号。可以全新开始、复制现有的，或者用原来的那份。换号后接着同一段对话继续。窗口也可以在 ThingPrism 自己的终端里运行，在页面上看画面、打字，不管它在这台还是另一台电脑上 |
| **代理** | 每个账号固定一个出口，显示国家、延迟记录和 IP 质量。代理连不上或换了国家，用它的账号会先暂停，绝不改成直连 |
| **对话** | 打开厂商自己的网站，每个账号各自登录、互不影响；在桌面版里直接显示，或者用你的 Chrome、Edge 打开单独的窗口 |
| **独立空间** | 每个账号有自己的目录、浏览器数据和设置。时区和语言跟着代理走，也可以自己改；检查一次就能看到网站会看到什么 |
| **电脑** | 把自己的电脑连到服务器，使用上面的账号；换电脑时，把账号放进一个用密码锁住的文件带走 |
| **同步** | 几台电脑保持同一份名单：账号、标签、备注、代理和号池。加密后才经过服务器，服务器和它的管理员都看不到 |
| **随时看到** | 鼠标停在菜单栏图标上就看到额度；悬浮看板自己选指标、自己排；Mac 上还有系统小组件。需要你处理时，通知写明是谁、怎么了，并带上按钮 |
| **网关** | 给其他应用一个地址和一把密钥，兼容 OpenAI、Anthropic 和 Gemini 协议，能设备用顺序和每个应用的 token 上限。它用的是 API Key，不是订阅账号的登录 |
| **技能与 MCP** | Codex、Claude Code 等工具共用一份清单：在别处装的这里也能看到，每一项给谁用由你决定 |
| **用量** | 按账号、项目和模型统计 token，输入、缓存、输出和思考分开计 |
| **日志** | 一次操作一条记录：每一步、哪里失败、为什么，旁边就是解决按钮。密钥、密码和对话内容从不写入 |
| **备份** | 每天自动备份，在页面上恢复（PostgreSQL 用命令恢复），下载的文件用密码锁住。订阅账号的登录不会放进备份 |
| **团队** | 多人共用一台服务器：所有者、管理员、成员、只读四种角色，邀请，共享号池和代理，分配公司买的席位，每月上限。对话内容和成员自己的账号别人看不到 |
| **语言** | 简体中文和英文 |

## 技术栈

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

## 快速开始

### 环境要求

| 组件 | 版本 | 用途 |
|------|------|------|
| Docker | 24+，含 Compose v2 | 运行 ThingPrism、本地开发、端到端测试 |
| Node.js | 22 或 24，含 corepack | 前端开发、桌面端构建 |
| uv | 0.13+ | 可选；未安装时后端命令在开发容器内执行 |
| Rust | stable | 仅桌面端构建需要 |

只运行 ThingPrism 时只需要 Docker，其余用于开发。

### 个人模式（Docker + SQLite）

最快的方式是使用 Docker Hub 上的预构建镜像 [`mqttsnet/thingprism`](https://hub.docker.com/r/mqttsnet/thingprism)（linux/amd64、linux/arm64）：

```bash
docker run -d --name thingprism --restart unless-stopped -p 127.0.0.1:8736:8736 -v thingprism-data:/data mqttsnet/thingprism:latest
docker exec thingprism cat /data/setup-token
```

打开 <http://127.0.0.1:8736>，用初始化令牌创建第一个管理员。数据库、账号空间和服务密钥都保存在 `thingprism-data` 卷中。

使用 Compose（在本仓库目录下）：

```bash
git clone https://github.com/mqttsnet/thingprism.git
cd thingprism
docker compose -f deploy/compose/compose.yaml up -d
docker compose -f deploy/compose/compose.yaml exec thingprism cat /data/setup-token
```

想运行自己构建的镜像，改用 `make image && make up`。

### 团队模式（Docker + PostgreSQL）

```bash
export THINGPRISM_DB_PASSWORD='请设置强密码'
docker compose -f deploy/compose/compose.team.yaml up -d
```

设置 `THINGPRISM_IMAGE=thingprism:local` 可以运行自己构建的镜像。服务默认只监听 `127.0.0.1:8736`。需要让其他机器访问时，请在前面部署 HTTPS 反向代理，并设置 `THINGPRISM_BIND=0.0.0.0` 和 `THINGPRISM_COOKIE_SECURE=true`。反向代理要把访客的地址追加到 `X-Forwarded-For`（不要照抄访客发来的值），并把 `THINGPRISM_FORWARDED_ALLOW_IPS` 设为代理的地址，例如 Docker 网关：这样安全日志和登录限制看到的才是访客，只对「这台电脑」或「同一网络」开放的网关也才知道请求从哪里来。

团队模式默认不允许成员填写内网地址（模型服务、MCP 服务器、代理）；需要时设置 `THINGPRISM_ALLOW_PRIVATE_ADDRESSES=true`。

API Key 和代理密码用服务密钥加密保存。没有设置 `THINGPRISM_SECRET_KEY`（至少 16 个字符）或 `THINGPRISM_SECRET_KEY_FILE` 时，ThingPrism 在 `/data/secret-key` 生成一个，请随数据卷一起备份。服务密钥变了，管理员需要重新填写 API Key。

可选：用 Google 或 GitHub 登录。在 Google Cloud 控制台创建「Web 应用」类型的 OAuth 客户端，或在 GitHub 创建 OAuth App，回调地址填 `https://<你的域名>/api/auth/oauth/google/callback`（GitHub 为 `…/github/callback`）。然后设置 `THINGPRISM_PUBLIC_URL=https://<你的域名>`，以及 `THINGPRISM_GOOGLE_CLIENT_ID` 和 `THINGPRISM_GOOGLE_CLIENT_SECRET`，或 `THINGPRISM_GITHUB_CLIENT_ID` 和 `THINGPRISM_GITHUB_CLIENT_SECRET`（GitHub Enterprise Server 另设 `THINGPRISM_GITHUB_URL`）。第三方账号不会自动创建用户：它的已验证邮箱与某个用户相同时，第一次登录自动绑定；其他情况下先用密码登录，再到右上角「我的账户 → 第三方登录」中绑定。

可选：开放注册。第一个管理员就是超级管理员，在首次初始化时、之后在「设置 → 管理 → 注册与登录」中选择谁能注册：不开放（账号由管理员新建，成员由工作区邀请）、凭注册链接，或者开放注册（可要求管理员审核）。平台管理员在「注册链接」中生成可限人数和有效期的链接，在「用户」中审核、停用和重置用户，在「工作区」中决定每个工作区开通哪些功能、最多多少成员和账号；他们只看到工作区的归属和规模，看不到内容。要用邮箱验证码确认邮箱，配置发信服务：`THINGPRISM_SMTP_HOST`、`THINGPRISM_SMTP_PORT`（默认 587）、`THINGPRISM_SMTP_SECURITY`（默认 `starttls`，也可以是 `ssl` 或 `none`）、`THINGPRISM_SMTP_USERNAME`、`THINGPRISM_SMTP_PASSWORD` 和 `THINGPRISM_MAIL_FROM`。这个发信服务只发注册验证码、审核通知和测试邮件；邀请和通知走各工作区在「设置 → 管理 → 发信邮箱」里配置的邮箱。唯一的超级管理员无法登录时，运行 `docker compose exec thingprism thingprism users reset-password <邮箱> --stdin` 或 `users set-role <邮箱> superadmin`。

### 连接自己的电脑

OpenAI 和 Claude 的账号留在各人自己的电脑上，不在容器里：

1. 在服务器上打开「设置 → 电脑 → 连接电脑」，复制链接。链接 10 分钟内有效，用一次就作废。
2. 在自己的电脑上安装[桌面版](#桌面应用macoswindowslinux)，打开「设置 → 电脑 → 连接到服务器」，把链接贴进去。

没有屏幕的 Linux 电脑（服务器、NAS，x64 或 arm64）不用装桌面版：在「连接电脑」里选「没有屏幕」，复制那一行命令，在那台电脑的终端里运行。程序从本项目的 GitHub Release 下载，核对校验值后装进你自己的文件夹（`~/.thingprism`、`~/.local/bin`），不需要 root。它在后台工作；有 systemd 的系统重启后自动连回来，没有的会告诉你开机时要运行哪一行。然后在那台电脑上：

| 命令 | 做什么 |
|------|------|
| `thingprism open` | 列出这台电脑上的窗口，选一个打开 |
| `thingprism open <窗口>` | 在当前终端打开一个窗口，检查和页面上的按钮一样：代理不通就不开。按 Ctrl+] 离开，窗口继续运行 |
| `thingprism attach <窗口>` | 接上一个已经开着的窗口 |
| `thingprism update` | 换成最新版，开着的窗口不受影响 |
| `thingprism uninstall` | 断开所有服务器，删掉程序和开机自启。账号的登录会留下，加 `--forget` 一起删 |

需要 glibc 2.28 或更新：Debian 10、Ubuntu 20.04、RHEL 8 起。Alpine 还不支持。GitHub 打不开时，可以用 `THINGPRISM_MIRROR` 指定从哪里下载程序文件；脚本本身请始终从官方地址取，校验值写在它里面。完全打不开 GitHub 的电脑，照页面上「GitHub 打不开？」的三步做：在别的电脑上下载 `connect.sh` 和安装文件，拷过去，在那个文件夹里运行给出的那一行。更新也一样，用新版本的两个文件运行 `THINGPRISM_FROM=. sh connect.sh --update`。

这台电脑属于你。登录信息留在电脑上，和桌面版里你自己的账号分开存放。由电脑主动连接服务器，不需要在路由器上开放端口；服务器不在你自己的网络里时，必须使用 HTTPS。两边都可以随时断开。

### 升级

```bash
docker compose -f deploy/compose/compose.yaml pull
docker compose -f deploy/compose/compose.yaml up -d
```

新版本启动时执行数据库迁移。SQLite 会先把数据库备份到 `/data/backups/`；PostgreSQL 请自己先用 `pg_dump` 或 `thingprism backup`（见下）备份。迁移要么全部完成，要么什么都没改：中途失败或断电时数据库和原来一样，日志会说明原因和处理办法。用 `docker run` 部署的，拉取新镜像后用同一个数据卷重建容器。不支持降级：数据库如果被更新的版本或其他分支的构建迁移过，服务不会启动，只在日志里说明是哪个版本迁移的、最新的备份在哪，然后退出。每次发布前都会在 SQLite 和 PostgreSQL 上演练升级。详见[更新与维护](docs/release-maintenance.md)。

**备份与恢复**：`docker compose exec -T thingprism thingprism backup -o - > thingprism-backup.tar.gz` 在服务运行时把数据库和自动生成的服务密钥写进一个文件（SQLite 和 PostgreSQL 都适用，两者之间也能互相恢复）。恢复到一个没有数据的安装：先 `docker compose stop thingprism`，再 `docker compose run --rm -T thingprism thingprism restore - < thingprism-backup.tar.gz`，然后 `docker compose up -d`。订阅账号的登录不在里面：它们只存在于各台电脑上，换电脑后重新登录一次。这个文件能解开保存的密钥和密码，请妥善保管。详见[更新与维护](docs/release-maintenance.md)的「备份与恢复」。

### 桌面应用（macOS、Windows、Linux）

从[最新的 Release](https://github.com/mqttsnet/thingprism/releases/latest) 下载对应系统的安装包：macOS 用 `.dmg`（Apple 芯片或 Intel），Windows x64 用 `-setup.exe` 或 `.msi`，Linux x64 与 arm64 用 `.deb`、`.rpm` 或 `.AppImage`。可以用 Release 里的 `SHA256SUMS.txt` 校验下载的文件。安装包暂未签名，第一次打开时系统会拦一下：

- **macOS**：把 ThingPrism 拖进「应用程序」再打开。系统提示无法验证时点「完成」，然后到「系统设置 → 隐私与安全性」，往下找到 ThingPrism，点旁边的「仍要打开」，提示再次出现时点「打开」。只需要这一次。也可以在终端执行一次 `xattr -dr com.apple.quarantine /Applications/ThingPrism.app`。第一次启动时系统要检查应用，最长可能需要一分钟。
- **Windows**：出现 SmartScreen 提示时选「更多信息 → 仍要运行」。
- **Linux**：`.AppImage` 需要 FUSE 2（Ubuntu 24.04 装 `libfuse2t64`，Ubuntu 22.04 和 Debian 装 `libfuse2`，Fedora 装 `fuse-libs`），并加上执行权限（`chmod +x`）。`.deb` 和 `.rpm` 会自动装好依赖。

自己构建安装包：

```bash
pnpm install
pnpm --filter @thingprism/desktop build
```

构建过程会把服务端和 Web 界面打包成 sidecar，并在 `apps/desktop/src-tauri/target/release/bundle/` 下生成各平台安装包。本机没有 Rust 工具链时，可以运行 `make desktop-linux` 在 Docker 中构建 Linux 安装包。详见 [apps/desktop](apps/desktop/README.md)。

### 手机应用（iOS、Android）

手机应用连接你的 ThingPrism 服务器（Docker 版或桌面版），显示它为手机排版的网页界面：底部标签栏、iOS 风格的导航；应用本身不保存数据。用手机浏览器打开 ThingPrism 也是同样的布局。从[最新的 Release](https://github.com/mqttsnet/thingprism/releases/latest) 下载，填写在浏览器里打开 ThingPrism 的地址即可。手机和服务器在同一局域网时，服务器启动前设置 `THINGPRISM_BIND=0.0.0.0`。

- **iOS**：`.ipa` 没有签名，安装前请自行签名：手机上的自签工具，电脑上的 AltStore、Sideloadly 配合 Apple ID，或者你自己的证书。
- **Android**：直接安装 `.apk`，系统提示时允许浏览器或文件管理器安装应用。

自己构建见 [apps/mobile](apps/mobile/README.md)。

### 本地开发

```bash
make dev       # API 热重载 + Vite，访问 http://127.0.0.1:5173（初始化令牌：thingprism-dev）
make check     # 格式、lint、类型、单元测试、OpenAPI 契约、版本一致性
make test-pg   # 后端测试跑在 PostgreSQL 上
make image && make smoke && make upgrade-release && make e2e   # 镜像冒烟测试、从已发布镜像升级的演练，然后在 SQLite 和 PostgreSQL 上跑浏览器测试
```

运行 `make help` 查看全部命令。

## 项目结构

```
thingprism/
├── apps/
│   ├── web/                # Web 界面（Vue 3、Naive UI）；src/features/<name>/ 对应一个产品模块
│   ├── desktop/            # 桌面壳（Tauri 2），以 sidecar 方式运行服务端
│   └── mobile/             # 手机壳（Capacitor，iOS 和 Android），连接服务器
├── server/
│   └── src/thingprism/
│       ├── core/           # 配置、数据库、ID、错误、安全、迁移
│       ├── modules/        # 每个领域一个包：api、service、models、schemas
│       ├── runner/         # 在电脑上做事：账号空间、登录、启动官方工具
│       ├── integrations/   # AI 厂商（每家一个目录）、代理、模型协议、工具设置、邮件
│       └── migrations/     # Alembic，只前进不回滚
├── contracts/              # 由服务端生成的 OpenAPI 文档
├── e2e/                    # 针对 Docker 镜像的 Playwright 浏览器测试
├── deploy/
│   ├── docker/             # 运行镜像
│   └── compose/            # 个人、团队、开发三套编排
├── docs/                   # 架构与发版文档
└── scripts/                # 版本同步、镜像冒烟测试、升级演练、发布
```

## 文档

| 文档 | 内容 |
|------|------|
| [架构](docs/architecture.md) | 运行形态、模块、账号与代理的边界、安全、技术栈、本地验证 |
| [更新与维护](docs/release-maintenance.md) | 镜像与桌面端发布、升级、备份、恢复 |

贡献约定见 [AGENTS.md](AGENTS.md) 和 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 路线图

| 版本 | 范围 | 状态 |
|------|------|------|
| 0.1 | 账号、号池、代理、工作、对话、网关、技能与 MCP、用量、日志、团队、连接电脑；macOS、Windows、Linux 桌面版和 Docker | 已发布 |
| 0.2 | 几台电脑同步、菜单栏速览、悬浮看板、Mac 小组件、Codex 额度重置和多个工作区、从 CC Switch 导入 | 当前版本 |
| 之后 | 连接没有屏幕的电脑、更多官方工具、用手机操作自己的电脑 | 开发中 |

## 使用与授权

ThingPrism 以 [Apache License 2.0](LICENSE) 发布。在遵守该许可证的前提下，可以使用、修改和分发，包括商业用途。

请只使用自己拥有或已获授权的账号，并遵守各厂商的服务条款。ThingPrism 不包含指纹伪装、反检测、验证码破解和采集功能，不转售、不共享订阅，也不接受此类贡献。各产品的名称和标志归其所有者，ThingPrism 与它们没有隶属关系。

## Star 趋势

<a href="https://star-history.com/#mqttsnet/thingprism&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=mqttsnet/thingprism&type=Date&theme=dark" />
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=mqttsnet/thingprism&type=Date" />
    <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=mqttsnet/thingprism&type=Date" />
  </picture>
</a>

## 贡献者

<a href="https://github.com/mqttsnet/thingprism/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=mqttsnet/thingprism&max=100&columns=12" alt="Contributors" />
</a>

欢迎参与贡献。提交 PR 前请先阅读[贡献指南](CONTRIBUTING.md)。

## 联系我们

- 问题反馈与功能建议：[GitHub Issues](https://github.com/mqttsnet/thingprism/issues)
- 提交 PR：[GitHub Pull Requests](https://github.com/mqttsnet/thingprism/pulls)
- 商务合作：[mqttsnet@163.com](mailto:mqttsnet@163.com)
- 微信公众号：微信搜一搜 MqttsNet

> **说明：** Bug 反馈、功能建议和技术讨论的唯一官方渠道是 [GitHub Issues](https://github.com/mqttsnet/thingprism/issues)。

## 相关项目

- [thinglinks](https://github.com/mqttsnet/thinglinks)：MqttsNet 社区的多租户云物联网平台

---

<div align="center">

Copyright &copy; 2026-present [MqttsNet](https://mqttsnet.com). 基于 [Apache License 2.0](LICENSE) 发布。

</div>
