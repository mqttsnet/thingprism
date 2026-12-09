<div align="center">

<a href="https://github.com/mqttsnet/thingprism">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img src="docs/images/logo.svg" alt="ThingPrism" width="360">
  </picture>
</a>

# ThingPrism 内容运营工作台

**可自托管的内容运营工作台：作品与修订 · 一稿多平台 · 账号隔离 · 防重复发布**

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
[![Docs](https://img.shields.io/badge/文档-产品蓝图-2EA44F?style=for-the-badge)](docs/product-blueprint.md)

</div>

---

> [!NOTE]
> ThingPrism 处于早期开发阶段。M0 至 M2 已完成：部署、登录和工作区；编辑器、修订、素材和导出；AI 辅助和资料。平台稿在 M3 交付。目前请勿用于生产数据。

## 平台简介

ThingPrism 是一个可自托管的内容运营工作台，面向在多个平台发布图文内容的个人创作者和小团队。

每一份内容是一个**作品**。你在这里撰写和修订它，每次保存的修订都会保留。从同一份母稿可以为每个平台派生一份**平台稿**，由对应的平台账号发出。每个账号运行在各自独立的浏览器环境里，经由各自绑定的代理访问平台。同一份内容不会被重复提交。

创作阶段不需要平台账号、AI 模型或外网。ThingPrism 可以作为单个 Docker 容器配合 SQLite 供个人使用，配合 PostgreSQL 供团队使用，也可以作为桌面应用运行在 macOS、Windows 和 Linux 上。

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
```

所有角色使用同一个镜像。个人模式和桌面应用在一个进程里运行全部角色（`thingprism all`）。团队模式可以横向扩展 `api`，并把 `runner` 节点部署在服务器或成员电脑上。`worker` 随排期任务上线，`runner` 随发布能力在 M4 上线。详见[架构](docs/architecture.md)。

## 核心特性

| 特性 | 说明 | 里程碑 |
|------|------|--------|
| **作品与修订** | 图文编辑器；可编辑的草稿，多窗口同时编辑时能识别冲突；保存后的修订不可变 | M1 |
| **素材与导出** | 按内容寻址存储的图片素材库，被引用的素材不会被删除；导出离线 HTML、Markdown 和纯文本 | M1 |
| **AI 辅助** | 接入任意 OpenAI 兼容模型：生成大纲和初稿、改写选中段落。建议经人工确认后才成为修订 | M2 |
| **资料** | 摘录和笔记随作品保存，可作为 AI 的上下文 | M2 |
| **平台稿** | 从母稿为每个平台派生一份平台稿。母稿更新时提示对照，不覆盖人工修改 | M3 |
| **账号、环境与代理** | 每个账号一个独立的浏览器环境和代理；同一账号同一时间只允许一个操作；成员可以远程接管画面，但拿不到 Cookie | M4 |
| **安全发布** | 冻结发布快照，请求幂等。结果未知的任务转人工核对，不自动重试 | M4 |
| **团队** | 工作区与五种角色（所有者、管理员、运营、编辑、只读）；成员管理与审计日志 | M0 / M4 |
| **复盘** | 发布记录、回执、失败原因和统计；旧数据导入 | M5 |
| **部署** | Docker（SQLite 或 PostgreSQL），以及 macOS、Windows、Linux 桌面应用 | M0 |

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

### 个人模式（Docker + SQLite）

```bash
git clone https://github.com/mqttsnet/thingprism.git
cd thingprism
make image    # 构建 thingprism:local
make up       # 启动 deploy/compose/compose.yaml
docker compose -f deploy/compose/compose.yaml exec thingprism cat /data/setup-token
```

打开 <http://127.0.0.1:8736>，用初始化令牌创建第一个管理员。数据保存在 `thingprism-data` 卷中。不想自己构建？跳过 `make image`，直接运行 `docker compose -f deploy/compose/compose.yaml up -d`，会从 Docker Hub 拉取预构建镜像 [`mqttsnet/thingprism`](https://hub.docker.com/r/mqttsnet/thingprism)（linux/amd64、linux/arm64）。

### 团队模式（Docker + PostgreSQL）

```bash
export THINGPRISM_DB_PASSWORD='请设置强密码'
THINGPRISM_IMAGE=thingprism:local docker compose -f deploy/compose/compose.team.yaml up -d
```

服务默认只监听 `127.0.0.1:8736`。需要让其他机器访问时，请在前面部署 HTTPS 反向代理，并设置 `THINGPRISM_BIND=0.0.0.0` 和 `THINGPRISM_COOKIE_SECURE=true`。

模型和搜索服务的 API Key 用服务密钥加密保存。没有设置 `THINGPRISM_SECRET_KEY`（至少 16 个字符）或 `THINGPRISM_SECRET_KEY_FILE` 时，ThingPrism 在 `/data/secret-key` 生成一个，请随数据卷一起备份。服务密钥变了，管理员需要重新填写 API Key。

可选：用 Google 或 GitHub 登录。在 Google Cloud 控制台创建「Web 应用」类型的 OAuth 客户端，或在 GitHub 创建 OAuth App，回调地址填 `https://<你的域名>/api/auth/oauth/google/callback`（GitHub 为 `…/github/callback`）。然后设置 `THINGPRISM_PUBLIC_URL=https://<你的域名>`，以及 `THINGPRISM_GOOGLE_CLIENT_ID` 和 `THINGPRISM_GOOGLE_CLIENT_SECRET`，或 `THINGPRISM_GITHUB_CLIENT_ID` 和 `THINGPRISM_GITHUB_CLIENT_SECRET`（GitHub Enterprise Server 另设 `THINGPRISM_GITHUB_URL`）。第三方账号不会自动创建用户：它的已验证邮箱与某个用户相同时，第一次登录自动绑定；其他情况下先用密码登录，再到「账号与登录」中绑定。

可选：开放邮箱验证码注册。发信服务用 `THINGPRISM_SMTP_HOST`、`THINGPRISM_SMTP_PORT`（默认 587）、`THINGPRISM_SMTP_SECURITY`（默认 `starttls`，也可以是 `ssl` 或 `none`）、`THINGPRISM_SMTP_USERNAME`、`THINGPRISM_SMTP_PASSWORD` 和 `THINGPRISM_MAIL_FROM` 配置。第一个管理员就是超级管理员，在「系统管理 → 注册与登录」中发送测试邮件、开放注册，并可以只允许某些邮箱域名；新用户注册后得到一个自己的工作区。超级管理员在「系统管理 → 用户」中新建和停用用户、重置密码、设置超级管理员。

### 桌面应用（macOS、Windows、Linux）

```bash
pnpm install
pnpm --filter @thingprism/desktop build
```

构建过程会把服务端和 Web 界面打包成 sidecar，并在 `apps/desktop/src-tauri/target/release/bundle/` 下生成各平台安装包。本机没有 Rust 工具链时，可以运行 `make desktop-linux` 在 Docker 中构建 Linux 安装包。桌面安装包暂未签名。详见 [apps/desktop](apps/desktop/README.md)。

### 本地开发

```bash
make dev      # API 热重载 + Vite，访问 http://127.0.0.1:5173（初始化令牌：thingprism-dev）
make check    # 格式、lint、类型、单元测试、OpenAPI 契约、版本一致性
make test-pg  # 后端测试跑在 PostgreSQL 上
make image && make smoke && make e2e   # 镜像冒烟测试，然后在 SQLite 和 PostgreSQL 上跑浏览器测试
```

运行 `make help` 查看全部命令。

## 项目结构

```
thingprism/
├── apps/
│   ├── web/                # Web 界面（Vue 3、Naive UI）；src/features/<name>/ 对应一个产品模块
│   └── desktop/            # 桌面壳（Tauri 2），以 sidecar 方式运行服务端
├── server/
│   └── src/thingprism/
│       ├── core/           # 配置、数据库、ID、错误、安全、迁移
│       ├── modules/        # 每个领域一个包：api、service、models、schemas
│       └── migrations/     # Alembic，只前进不回滚
├── contracts/              # 由服务端生成的 OpenAPI 文档
├── e2e/                    # 针对 Docker 镜像的 Playwright 浏览器测试
├── deploy/
│   ├── docker/             # 运行镜像
│   └── compose/            # 个人、团队、开发三套编排
├── docs/                   # 产品与工程文档
└── scripts/                # 版本同步、镜像冒烟测试、品牌资源
```

## 文档

| 文档 | 内容 |
|------|------|
| [产品蓝图](docs/product-blueprint.md) | 范围、领域模型、目录、分期 |
| [架构](docs/architecture.md) | 运行形态、进程、技术栈、本地验证 |
| [更新与维护](docs/release-maintenance.md) | 镜像与桌面端发布、升级、恢复 |
| [方案评审](docs/design-review.md) | 各项取舍及其依据 |
| [开发交接](docs/claude-handoff.md) | 里程碑任务与验收标准 |

贡献约定见 [AGENTS.md](AGENTS.md) 和 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 路线图

| 里程碑 | 范围 | 状态 |
|--------|------|------|
| M0 工程骨架 | monorepo、CI、迁移、OpenAPI 类型、首个管理员、工作区、Docker 与桌面端构建 | 已完成 |
| M1 创作闭环 | 作品库、编辑器、草稿与修订、素材、导出 | 已完成 |
| M2 AI 与资料 | 模型配置、大纲与初稿、改写、建议、资料 | 已完成 |
| M3 平台稿 | 平台能力、平台稿、封面裁切、按平台预览与导出 | 下一阶段 |
| M4 账号与发布 | 成员、账号、环境、代理、执行节点、远程接管、快照、任务、排期 | 计划中 |
| M5 复盘与 1.0 | 统计、回执、旧数据导入、诊断导出、1.0 发布 | 计划中 |

各阶段的验收标准见[产品蓝图](docs/product-blueprint.md#5-分期与验收)。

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
