<div align="center">

<a href="https://github.com/mqttsnet/thingprism">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img src="docs/images/logo.svg" alt="ThingPrism" width="360">
  </picture>
</a>

# ThingPrism

**可自托管的 AI 运营自动化平台：AI 任务与 MCP · 账号隔离 · 内容创作与分发 · 用户、工作区与权限**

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

> [!NOTE]
> ThingPrism 0.0.9 是预览版。M0 至 M5 已完成，只差 1.0 发版。小红书、抖音、快手、闲鱼的发布在模拟平台页面上验证过，还没有用真实平台账号验证。Instagram、Facebook、Threads、X、LinkedIn、TikTok、YouTube、Pinterest、Bluesky 通过官方接口发布，只在模拟接口上验证过，还没有对接真实平台验证。请做好备份，暂不要用于生产数据。

## 平台简介

ThingPrism 是一个可自托管的 AI 运营自动化平台：把团队在各个平台上反复要做的运营工作交给 AI 任务和自动化，人负责授权、确认和兜底。用户与注册、工作区（每个团队的数据相互隔离）、角色与权限、带独立环境的平台账号、AI 任务和 MCP 是所有业务共用的底座，平台管理员决定每个工作区开通哪些模块。第一个业务模块是内容创作与分发，面向在多个平台发布图文内容的个人创作者和团队。

**支持的平台**，通过各平台的网页端发布：

![Xiaohongshu](https://img.shields.io/badge/%E5%B0%8F%E7%BA%A2%E4%B9%A6-FF2442?style=for-the-badge&logo=xiaohongshu&logoColor=white) ![Douyin](https://img.shields.io/badge/%E6%8A%96%E9%9F%B3-000000?style=for-the-badge&logo=tiktok&logoColor=white) ![Kuaishou](https://img.shields.io/badge/%E5%BF%AB%E6%89%8B-FF4906?style=for-the-badge&logo=kuaishou&logoColor=white) ![Xianyu](https://img.shields.io/badge/%E9%97%B2%E9%B1%BC-FFE60F?style=for-the-badge)

**海外平台**，通过各平台的官方接口发布（不需要浏览器）：

![Instagram](https://img.shields.io/badge/Instagram-E4405F?style=for-the-badge&logo=instagram&logoColor=white) ![Facebook](https://img.shields.io/badge/Facebook-0866FF?style=for-the-badge&logo=facebook&logoColor=white) ![Threads](https://img.shields.io/badge/Threads-000000?style=for-the-badge&logo=threads&logoColor=white) ![X](https://img.shields.io/badge/X-000000?style=for-the-badge&logo=x&logoColor=white) ![LinkedIn](https://img.shields.io/badge/LinkedIn-0A66C2?style=for-the-badge&logo=linkedin&logoColor=white) ![TikTok](https://img.shields.io/badge/TikTok-000000?style=for-the-badge&logo=tiktok&logoColor=white) ![YouTube](https://img.shields.io/badge/YouTube-FF0000?style=for-the-badge&logo=youtube&logoColor=white) ![Pinterest](https://img.shields.io/badge/Pinterest-BD081C?style=for-the-badge&logo=pinterest&logoColor=white) ![Bluesky](https://img.shields.io/badge/Bluesky-0285FF?style=for-the-badge&logo=bluesky&logoColor=white)

每一份内容是一个**作品**。你在这里撰写和修订它，每次保存的修订都会保留。从同一份母稿为每个平台派生一份**平台稿**，按该平台的字段和限制检查。平台稿由**平台账号**发出：网页端发布的平台，每个账号有自己的浏览器环境和代理，运行在某个**执行节点**上，可以是服务本身，也可以是另一台电脑；海外平台的账号授权一次后，由服务端通过官方接口发布。登录和验证始终由人完成，同一份内容不会被重复提交。

创作阶段不需要平台账号、AI 模型或外网。ThingPrism 可以作为单个 Docker 容器配合 SQLite 供个人使用，配合 PostgreSQL 供团队使用，也可以作为桌面应用运行在 macOS、Windows 和 Linux 上。

## 界面预览

用 Docker 镜像和虚构的数据截取（`make screenshots`）。

<p align="center"><img src="docs/images/screenshots/workbench.png" alt="工作台" width="100%"><br><sub>工作台：需要你处理的事、关键数字和接下来的发布</sub></p>

<table>
  <tr>
    <td width="50%"><img src="docs/images/screenshots/editor.png" alt="编辑器" width="100%"><br><sub>写母稿</sub></td>
    <td width="50%"><img src="docs/images/screenshots/variant.png" alt="平台稿" width="100%"><br><sub>小红书平台稿：发布前检查和手机预览</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/screenshots/accounts.png" alt="平台账号" width="100%"><br><sub>平台账号</sub></td>
    <td width="50%"><img src="docs/images/screenshots/calendar.png" alt="排期日历" width="100%"><br><sub>排期日历</sub></td>
  </tr>
</table>

## 系统架构

```mermaid
flowchart LR
  subgraph 客户端
    WEB["Web 界面<br/>Vue 3"]
    DESK["桌面应用<br/>Tauri 2"]
  end
  subgraph Server["ThingPrism 服务 · Python"]
    API["api<br/>FastAPI"]
    WORKER["worker<br/>任务与排期"]
    RUNNER["runner<br/>浏览器环境"]
  end
  DB[("SQLite / PostgreSQL")]
  BLOB[("文件存储")]
  WEB --> API
  DESK --> API
  API --> DB
  API --> BLOB
  WORKER --> DB
  RUNNER -- 租约 --> API
  RUNNER -- 账号绑定的代理 --> PLATFORMS(["内容平台"])
  WORKER -- 官方接口 --> OVERSEAS(["海外平台"])
```

所有角色使用同一个镜像。默认的 `thingprism all` 在一个进程里提供 API 和 Web 界面、执行排期，并运行内置的「本机」执行节点；个人模式、团队模式和桌面应用都用它启动。团队模式可以把这个进程启动多个副本、前面放负载均衡：每个副本都提供 API 和 Web 界面，排期和「本机」执行节点只在持有数据库中调度租约的那个副本里运行。`thingprism runner` 在另一台电脑上运行执行节点，它主动连接服务端，可以位于 NAT 之后。详见[架构](docs/architecture.md)。

## 核心特性

| 特性 | 说明 |
|------|------|
| **作品与修订** | 图文编辑器；可编辑的草稿，多窗口同时编辑时能识别冲突；保存后的修订不可变，可以从历史恢复 |
| **素材与导出** | 按内容寻址存储的图片素材库，被引用的素材不会被删除；导出离线 HTML、Markdown 和纯文本 |
| **AI 辅助** | 接入任意 OpenAI 兼容模型：生成大纲和初稿、改写选中段落。模型输出先成为建议，确认后才改动文稿 |
| **AI 任务** | 一句话交代一件事，AI 用 ThingPrism 自己的功能去做：查看、写稿、生成平台稿、检查登录、排期发布，每一步都看得到。发布前一定先问你，改文稿只给建议。可以每天或每周定时运行，常用的事有模板 |
| **MCP 服务** | Claude Code、Claude Desktop、Cursor 等 MCP 客户端用个人访问令牌使用同一套工具；令牌分只读、可修改、可发布，不超过本人角色，随时可以撤销 |
| **海外平台** | Instagram、Facebook 主页、Threads、X、LinkedIn、TikTok、YouTube、Pinterest、Bluesky 通过官方接口发布：管理员接入一次各平台的开发者应用，成员在平台自己的页面上授权账号（Bluesky 用应用密码），由服务端直接发布，不需要浏览器、执行节点和代理。授权加密保存、自动续期 |
| **资料** | 网页、笔记和文档（PDF、DOCX、Markdown）随作品保存，可作为 AI 的上下文；可选通过 SearXNG 或 Brave 联网搜索 |
| **平台稿** | 从母稿为每个平台派生一份平台稿，按平台显示字段和字数限制，裁切封面。母稿更新时提示对照，不覆盖人工修改 |
| **账号与环境** | 每个账号一个独立的浏览器环境和代理，同一账号同一时间只做一件事。通过远程画面登录或接管，看不到 Cookie。排期发布前自动检查登录，账号详情里有完整的时间线 |
| **批量管理账号** | 按平台、状态、标签和负责人筛选；批量修改、暂停或检查登录；从表格粘贴或选择 CSV 文件批量添加账号，把清单导出到表格；批量粘贴代理并检测出口 IP |
| **执行节点** | 内置「本机」节点，其他电脑凭一次性 Token 接入；每个节点保管自己账号的浏览器资料 |
| **安全发布** | 冻结发布快照，请求幂等；排期日历。结果未知的任务转人工核对，不自动重试 |
| **团队** | 工作区与五种角色（所有者、管理员、运营、编辑、只读）；邀请链接、按账号授权和操作记录 |
| **邮件** | 管理员接入任意 SMTP 邮箱（内置 QQ 邮箱、163、腾讯企业邮、阿里云邮件推送、Gmail、Outlook 预设）；邀请成员可以直接发邮件；发布失败或结果待确认、账号需要登录或验证、执行节点离线、有人加入，合成一封简短的通知邮件。每个人自己选收哪些 |
| **复盘** | 按作品和账号统计结果，失败原因附处理建议；没有接入的平台数据显示为未接入，不做估算 |
| **维护** | 脱敏诊断包、备份与恢复（`thingprism backup` / `restore`）、SQLite 迁移前自动备份、升级演练、只读导入旧版数据 |
| **部署** | linux/amd64 和 linux/arm64 的 Docker 镜像（SQLite 或 PostgreSQL），以及 macOS、Windows、Linux 桌面应用 |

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

打开 <http://127.0.0.1:8736>，用初始化令牌创建第一个管理员。数据库、素材、浏览器资料和服务密钥都保存在 `thingprism-data` 卷中。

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

设置 `THINGPRISM_IMAGE=thingprism:local` 可以运行自己构建的镜像。服务默认只监听 `127.0.0.1:8736`。需要让其他机器访问时，请在前面部署 HTTPS 反向代理，并设置 `THINGPRISM_BIND=0.0.0.0` 和 `THINGPRISM_COOKIE_SECURE=true`。

**多个副本。** 叠加 `deploy/compose/compose.team.replicas.yaml`，在同一个地址后面用 nginx 运行 `THINGPRISM_REPLICAS`（默认 2）份服务：

```bash
docker compose -f deploy/compose/compose.team.yaml -f deploy/compose/compose.team.replicas.yaml up -d
```

各副本共用数据库和数据卷，任何一个都能应答任何请求，包括远端执行节点和远程接管；注册限流按所有副本合计。后台任务（邮件、AI 任务、官方接口发布、登录检查、「本机」执行节点）同时只在一个副本里运行，即持有调度租约的那个。它停下后由另一个接手：正常退出时 5 秒内接手，崩溃时在它的租约到期（30 秒）后接手。升级时先拉取镜像，停掉 `thingprism` 服务再启动，不让新旧版本的副本同时服务。

模型和搜索服务的 API Key 用服务密钥加密保存。没有设置 `THINGPRISM_SECRET_KEY`（至少 16 个字符）或 `THINGPRISM_SECRET_KEY_FILE` 时，ThingPrism 在 `/data/secret-key` 生成一个，请随数据卷一起备份。服务密钥变了，管理员需要重新填写 API Key。

可选：用 Google 或 GitHub 登录。在 Google Cloud 控制台创建「Web 应用」类型的 OAuth 客户端，或在 GitHub 创建 OAuth App，回调地址填 `https://<你的域名>/api/auth/oauth/google/callback`（GitHub 为 `…/github/callback`）。然后设置 `THINGPRISM_PUBLIC_URL=https://<你的域名>`，以及 `THINGPRISM_GOOGLE_CLIENT_ID` 和 `THINGPRISM_GOOGLE_CLIENT_SECRET`，或 `THINGPRISM_GITHUB_CLIENT_ID` 和 `THINGPRISM_GITHUB_CLIENT_SECRET`（GitHub Enterprise Server 另设 `THINGPRISM_GITHUB_URL`）。第三方账号不会自动创建用户：它的已验证邮箱与某个用户相同时，第一次登录自动绑定；其他情况下先用密码登录，再到「设置 → 登录方式」中绑定。

可选：开放注册。第一个管理员就是超级管理员，在首次初始化时、之后在「设置 → 平台管理 → 注册与登录」中选择谁能注册：不开放（账号由管理员新建，成员由工作区邀请）、凭注册链接，或者开放注册（可要求管理员审核）。平台管理员在「注册链接」中生成可限人数和有效期的链接，在「用户」中审核、停用和重置用户，在「工作区与功能」中决定每个工作区开通哪些模块、最多多少成员和平台账号；他们只看到工作区的归属和规模，看不到内容。要用邮箱验证码确认邮箱，配置发信服务：`THINGPRISM_SMTP_HOST`、`THINGPRISM_SMTP_PORT`（默认 587）、`THINGPRISM_SMTP_SECURITY`（默认 `starttls`，也可以是 `ssl` 或 `none`）、`THINGPRISM_SMTP_USERNAME`、`THINGPRISM_SMTP_PASSWORD` 和 `THINGPRISM_MAIL_FROM`。这个发信服务只发注册验证码、审核通知和测试邮件；邀请和通知走各工作区在「设置 → 邮件服务」里配置的邮箱。唯一的超级管理员无法登录时，运行 `docker compose exec thingprism thingprism users reset-password <邮箱> --stdin` 或 `users set-role <邮箱> superadmin`。

### 在其他电脑上运行执行节点

账号默认使用服务内置的「本机」执行节点。想把一些账号的浏览器放在另一台电脑上，在「执行节点」页面添加节点，页面会给出一次性 Token 和启动命令：

```bash
docker run -d --name thingprism-runner --restart unless-stopped -v thingprism-runner:/data mqttsnet/thingprism:latest thingprism runner --server https://thingprism.example.com --token tpr_...
```

执行节点主动连接服务端，可以位于 NAT 之后。执行节点要和服务端一起升级：两边只接受相同的协议版本。

### 升级

```bash
docker compose -f deploy/compose/compose.yaml pull
docker compose -f deploy/compose/compose.yaml up -d
```

新版本启动时执行数据库迁移。SQLite 会先把数据库备份到 `/data/backups/`；要连素材文件和浏览器环境一起备份，或者用的是 PostgreSQL，升级前先用 `thingprism backup`（见下）。用 `docker run` 部署的，拉取新镜像后用同一个数据卷重建容器。不支持降级：数据库如果被更新的版本或其他分支的构建迁移过，服务不会启动，只在日志里说明是哪个版本迁移的、最新的备份在哪，然后退出。每次发布前都会用上一个版本（SQLite 和 PostgreSQL）以及所有更早发布过的镜像做升级演练。详见[更新与维护](docs/release-maintenance.md)。

**备份与恢复**：`docker compose exec -T thingprism thingprism backup -o - > thingprism-backup.tar.gz` 在服务运行时把数据库、素材文件、本机的浏览器环境和自动生成的服务密钥写进一个文件（SQLite 和 PostgreSQL 都适用，两者之间也能互相恢复）。恢复到一个没有数据的安装：先 `docker compose stop thingprism`，再 `docker compose run --rm -T thingprism thingprism restore - < thingprism-backup.tar.gz`，然后 `docker compose up -d`。这个文件能解开保存的密码和登录状态，请妥善保管。详见[更新与维护](docs/release-maintenance.md)的「备份与恢复」。

### 桌面应用（macOS、Windows、Linux）

从[最新的 Release](https://github.com/mqttsnet/thingprism/releases/latest) 下载对应系统的安装包：macOS 用 `.dmg`（Apple 芯片或 Intel），Windows x64 用 `-setup.exe` 或 `.msi`，Linux x64 与 arm64 用 `.deb`、`.rpm` 或 `.AppImage`。可以用 Release 里的 `SHA256SUMS.txt` 校验下载的文件。安装包暂未签名，第一次打开时系统会拦一下：

- **macOS**：把 ThingPrism 拖进「应用程序」再打开。系统提示无法验证时点「完成」，然后到「系统设置 → 隐私与安全性」，在 ThingPrism 旁边点「仍要打开」。也可以在终端执行一次 `xattr -dr com.apple.quarantine /Applications/ThingPrism.app`。第一次启动时系统要检查应用，最长可能需要一分钟。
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
make dev-mock  # 同上，账号登录和发布对接模拟平台页面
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
│       ├── runner/         # 执行节点：浏览器环境、登录、发布
│       ├── integrations/   # 浏览器、平台适配、代理、模型、网页读取与搜索
│       └── migrations/     # Alembic，只前进不回滚
├── contracts/              # 由服务端生成的 OpenAPI 文档
├── e2e/                    # 针对 Docker 镜像的 Playwright 浏览器测试
├── tools/mock-platforms/   # 开发和测试用的模拟平台页面
├── deploy/
│   ├── docker/             # 运行镜像
│   └── compose/            # 个人、团队、开发三套编排
├── docs/                   # 架构与发版文档
└── scripts/                # 版本同步、镜像冒烟测试、升级演练、品牌资源
```

## 文档

| 文档 | 内容 |
|------|------|
| [架构](docs/architecture.md) | 运行形态、进程、执行节点协议、技术栈、本地验证 |
| [更新与维护](docs/release-maintenance.md) | 镜像与桌面端发布、升级、备份、恢复 |

贡献约定见 [AGENTS.md](AGENTS.md) 和 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 路线图

| 里程碑 | 范围 | 状态 |
|--------|------|------|
| M0 工程骨架 | monorepo、CI、迁移、OpenAPI 类型、首个管理员、工作区、Docker 与桌面端构建 | 已完成 |
| M1 创作闭环 | 作品库、编辑器、草稿与修订、素材、导出 | 已完成 |
| M2 AI 与资料 | 模型配置、大纲与初稿、改写、建议、资料 | 已完成 |
| M3 平台稿 | 平台能力、平台稿、封面裁切、按平台预览与导出 | 已完成 |
| M4 账号与发布 | 成员、账号、环境、代理、执行节点、远程接管、快照、任务、排期 | 已完成（模拟平台） |
| M5 复盘与 1.0 | 统计、回执、旧数据导入、诊断导出、1.0 发布 | 除 1.0 发版外已完成 |
| 账号运营 | 批量修改、批量导入代理、登录检查、账号时间线、批量添加与导出 CSV | 已完成（0.0.1） |
| AI 任务与 MCP | 调用工具的 AI 任务（确认、追加要求、定时、模板）；带个人访问令牌的 MCP 服务 | 已完成（0.0.1） |
| 海外平台 | 九个平台走官方接口：开发者应用、OAuth 与应用密码授权、自动续期、服务端发布 | 已完成（模拟接口） |
| 下一步 | 用真实平台账号验证发布；发布 1.0 | 计划中 |

## 使用与授权

ThingPrism 以 [Apache License 2.0](LICENSE) 发布。在遵守该许可证的前提下，可以使用、修改和分发，包括商业用途。

请只在自己拥有或已获授权的账号上使用 ThingPrism，并遵守各平台的服务条款。ThingPrism 不包含指纹伪装、反检测、验证码破解和平台采集功能，也不接受此类贡献。登录和验证始终由人完成。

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
