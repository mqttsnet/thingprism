<div align="center">

<a href="https://github.com/mqttsnet/thingprism">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img src="docs/images/logo.svg" alt="ThingPrism" width="360">
  </picture>
</a>

# ThingPrism

**모든 AI 계정을 한곳에서: 남은 한도 확인, 계정 풀, 계정별 프록시, 여러 창 동시 사용, 다른 앱을 위한 게이트웨이**

[English](README.md) | [简体中文](README.zh-CN.md) | [日本語](README.ja.md) | 한국어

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
> 0.1부터 ThingPrism은 AI 계정 허브입니다. 0.0.x의 콘텐츠 발행 플랫폼을 대체합니다. 업그레이드하면 사용자와 워크스페이스는 남고 이전 콘텐츠는 삭제됩니다. [0.0.x에서 업그레이드](#00x에서-업그레이드)를 참고하세요.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/overview-dark.png">
  <img src="docs/images/overview-light.png" alt="개요 화면: 지금 어떤 도구가 어떤 계정을 쓰는지, 각 할당량이 얼마나 남았는지 한눈에 봅니다. 데모 데이터입니다.">
</picture>

<sub>개요 화면: 지금 어떤 도구가 어떤 계정을 쓰는지, 각 할당량이 얼마나 남았는지 한눈에 봅니다. 데모 데이터입니다.</sub>

## 소개

프리즘은 한 줄기 빛을 여러 색으로 나눕니다. ThingPrism은 여러 AI 계정으로 들어가는 하나의 입구입니다. OpenAI와 Claude 구독 계정, 여러 제공사와 호환 API의 API 키를 지원합니다.

계정은 한 번만 추가합니다. 남은 한도를 확인하고, 풀이 알맞은 계정을 고르게 하고, 계정마다 전용 프록시와 공간을 두고, 계정을 바꾼 뒤에도 같은 대화를 이어 갑니다. 데이터는 내 컴퓨터에 남으며, 팀은 서버 한 대를 함께 쓸 수 있습니다.

계정을 쓰는 방법은 세 가지입니다.

| | 작업 | 대화 | 게이트웨이 |
|---|---|---|---|
| 용도 | 컴퓨터에서 할 일을 AI에 맡기기: 코드, 문서, 파일 | 제공사 사이트에서처럼 묻고 대화하기 | 다른 앱에서 AI 사용하기 |
| 방법 | 제공사의 명령줄 실행, Codex는 데스크톱 앱도 가능 | 제공사의 공식 사이트를 계정마다 분리된 공간에서 열기 | 주소 하나와 키 하나. OpenAI와 Anthropic 프로토콜 지원 |
| 지원 | Codex, Claude Code, Kimi Code, Grok Build, OpenCode, GitHub Copilot, Antigravity | ChatGPT, Claude, Gemini, Copilot, Grok, Perplexity, Doubao, Qwen, Kimi, DeepSeek 등 | OpenAI, Claude, Google, Grok, DeepSeek, Qwen, Kimi, Zhipu, Doubao, MiniMax, Mistral, OpenRouter, Ollama 및 기타 호환 API의 API 키 |

로그인은 항상 공식 프로그램과 공식 사이트에서 이루어집니다. ThingPrism은 로그인 정보를 컴퓨터 사이에 복사하지 않으며(내 로그인을 내 다른 컴퓨터로 옮길 수는 있습니다) 대화 내용도 기록하지 않습니다.

**데스크톱 앱과 Docker 중 무엇을 쓸까요?** 공식 도구와 공식 사이트에는 화면이 있는 컴퓨터가 필요합니다. 내 계정을 관리하려면 [데스크톱 앱](#데스크톱-앱macos-windows-linux)을 설치하세요. Docker 이미지는 서버입니다. 게이트웨이, API 키, 팀, 그리고 [연결된 컴퓨터](#내-컴퓨터-연결)를 맡으며 공식 도구는 들어 있지 않습니다.

## 아키텍처

```mermaid
flowchart LR
  subgraph C["클라이언트"]
    WEB["웹 UI<br/>Vue 3"]
    DESK["데스크톱 앱<br/>macOS · Windows · Linux"]
  end
  APPS(["다른 앱"])
  subgraph Server["ThingPrism 서버 · Python"]
    API["api<br/>계정, 풀, 프록시"]
    WORKER["worker<br/>한도와 작업"]
    RUNNER["runner<br/>공식 도구 실행"]
    GW["게이트웨이<br/>OpenAI / Anthropic 프로토콜"]
  end
  DB[("SQLite / PostgreSQL")]
  WEB --> API
  DESK --> API
  API --> DB
  WORKER --> DB
  RUNNER --> API
  RUNNER --> TOOLS(["공식 도구"])
  TOOLS -- 계정별 프록시 --> AI(["AI 제공사"])
  APPS --> GW
  GW -- API 키 --> AI
```

모든 역할은 하나의 이미지로 실행됩니다. 기본 명령인 `thingprism all`은 API와 웹 UI 제공, 그리고 실행 중인 컴퓨터에서의 작업을 하나의 프로세스에서 처리하며, 개인 모드·팀 모드·데스크톱 앱 모두 이것으로 시작합니다. 자세한 내용은 [아키텍처](docs/architecture.md)(중국어)를 참고하세요.

## 주요 기능

| 기능 | 설명 |
|------|------|
| **계정** | 제공사별로 정리하고 한도, 초기화 시각, 요금제, 태그, 상태를 한 목록에 표시. 제공사가 지원하는 방식으로 로그인: 브라우저, 링크 복사, 기기 코드, API 키, 이 컴퓨터의 기존 로그인 |
| **풀** | 내 계정 여러 개를 묶어 사용. 네 가지 선택 방식, 한도가 바닥나기 전 전환, 오류 후 대기, 선택 이유 표시 |
| **작업** | 같은 도구를 여러 창으로 열고 창마다 다른 계정 사용. 새로 시작, 기존 설정 복사, 원래 환경 중 선택. 계정을 바꿔도 같은 대화를 계속. ThingPrism 자체 터미널에서 실행하고, 다른 컴퓨터의 창도 페이지에서 사용 |
| **프록시** | 계정마다 출구 하나. 국가, 지연 기록, IP 품질 표시. 연결되지 않거나 국가가 바뀌면 계정을 일시 중지하며 직접 연결로 바꾸지 않습니다 |
| **대화** | 제공사의 공식 사이트를 계정마다 따로 로그인해 사용. 데스크톱 앱 안에서 보거나 Chrome, Edge의 별도 창으로 열기 |
| **전용 공간** | 계정마다 전용 디렉터리, 브라우저 데이터, 설정. 시간대와 언어는 프록시를 따르며 변경 가능. 사이트에 무엇이 보이는지도 확인 |
| **컴퓨터** | 내 컴퓨터를 서버에 연결해 그 안의 계정을 사용. 다른 컴퓨터로 옮길 때는 비밀번호로 잠근 파일에 계정을 담아 이동 |
| **게이트웨이** | 다른 앱을 위한 주소 하나와 키 하나. OpenAI와 Anthropic 프로토콜 지원, 대체 순서와 앱별 토큰 한도. 구독 로그인이 아니라 API 키를 사용합니다 |
| **스킬과 MCP** | Codex, Claude Code 등이 함께 쓰는 목록. 항목마다 어떤 도구에서 쓸지 선택 |
| **사용량** | 계정, 프로젝트, 모델별 토큰. 입력, 캐시, 출력, 추론을 따로 집계 |
| **로그** | 작업 하나에 기록 하나: 각 단계, 실패한 곳, 이유, 해결 버튼. 키, 비밀번호, 대화는 기록하지 않습니다 |
| **백업** | 매일 자동 백업, 페이지에서 복원(PostgreSQL은 명령으로), 비밀번호로 잠근 다운로드. 구독 로그인은 백업에 들어가지 않습니다 |
| **팀** | 서버 한 대를 여러 명이 함께 사용: 소유자, 관리자, 멤버, 읽기 전용 역할, 초대, 풀과 프록시 공유, 회사가 구매한 좌석 배정, 월 한도. 대화와 멤버 개인의 계정은 보이지 않습니다 |
| **언어** | 영어와 중국어 간체 |

## 기술 스택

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

## 빠른 시작

### 요구 사항

| 구성 요소 | 버전 | 용도 |
|-----------|------|------|
| Docker | 24 이상, Compose v2 | ThingPrism 실행, 개발, E2E 테스트 |
| Node.js | 22 또는 24(corepack 포함) | 프런트엔드 개발, 데스크톱 빌드 |
| uv | 0.13 이상 | 선택 사항. 설치되어 있지 않으면 백엔드 명령은 개발 컨테이너에서 실행됩니다 |
| Rust | stable | 데스크톱 빌드에만 필요 |

ThingPrism을 실행하기만 한다면 Docker만 있으면 됩니다. 나머지는 개발용입니다.

### 개인 모드(Docker + SQLite)

가장 빠른 방법은 Docker Hub의 미리 빌드된 이미지 [`mqttsnet/thingprism`](https://hub.docker.com/r/mqttsnet/thingprism)(linux/amd64, linux/arm64)을 사용하는 것입니다:

```bash
docker run -d --name thingprism --restart unless-stopped -p 127.0.0.1:8736:8736 -v thingprism-data:/data mqttsnet/thingprism:latest
docker exec thingprism cat /data/setup-token
```

<http://127.0.0.1:8736>에 접속해 설정 토큰으로 첫 번째 관리자를 만듭니다. 데이터베이스, 에셋, 브라우저 프로필, 서비스 키는 `thingprism-data` 볼륨에 저장됩니다.

Compose를 사용하는 경우(이 저장소를 클론해서):

```bash
git clone https://github.com/mqttsnet/thingprism.git
cd thingprism
docker compose -f deploy/compose/compose.yaml up -d
docker compose -f deploy/compose/compose.yaml exec thingprism cat /data/setup-token
```

직접 빌드한 이미지를 쓰려면 `make image && make up`을 실행하세요.

### 팀 모드(Docker + PostgreSQL)

```bash
export THINGPRISM_DB_PASSWORD='choose-a-strong-password'
docker compose -f deploy/compose/compose.team.yaml up -d
```

직접 빌드한 이미지를 쓰려면 `THINGPRISM_IMAGE=thingprism:local`을 설정하세요. 서비스는 기본적으로 `127.0.0.1:8736`에서만 수신합니다. 다른 컴퓨터에서 접속하려면 앞단에 HTTPS 리버스 프록시를 두고 `THINGPRISM_BIND=0.0.0.0`과 `THINGPRISM_COOKIE_SECURE=true`를 설정하세요.

API Key와 프록시 비밀번호는 서비스 키로 암호화해 저장합니다. `THINGPRISM_SECRET_KEY`(16자 이상)나 `THINGPRISM_SECRET_KEY_FILE`을 설정하지 않으면 `/data/secret-key`에 생성되므로 데이터 볼륨과 함께 백업하세요. 키가 바뀌면 관리자가 API Key를 다시 입력해야 합니다.

선택 사항: Google 또는 GitHub로 로그인할 수 있습니다. Google Cloud 콘솔에서 유형이 "웹 애플리케이션"인 OAuth 클라이언트를, 또는 GitHub에서 OAuth App을 만들고 콜백 URL로 `https://<호스트>/api/auth/oauth/google/callback`(GitHub는 `…/github/callback`)을 등록하세요. 그런 다음 `THINGPRISM_PUBLIC_URL=https://<호스트>`와 함께 `THINGPRISM_GOOGLE_CLIENT_ID`, `THINGPRISM_GOOGLE_CLIENT_SECRET` 또는 `THINGPRISM_GITHUB_CLIENT_ID`, `THINGPRISM_GITHUB_CLIENT_SECRET`을 설정합니다(GitHub Enterprise Server는 `THINGPRISM_GITHUB_URL`도 설정). 이 계정으로 사용자가 자동 생성되지는 않습니다. 인증된 이메일이 기존 사용자와 같으면 첫 로그인 때 연결되고, 그 밖의 경우에는 비밀번호로 로그인한 뒤 오른쪽 위 「我的账户 → 第三方登录」(다른 로그인 방법)에서 연결하세요.

선택 사항: 가입을 열 수 있습니다. 첫 관리자가 슈퍼 관리자입니다. 최초 설정 때, 그리고 이후 「设置 → 管理 → 注册与登录」에서 누가 가입할 수 있는지 고릅니다: 열지 않음(계정은 관리자가 만들고 멤버는 워크스페이스가 초대), 가입 링크가 있는 사람만, 또는 누구나(관리자 승인을 요구할 수 있음). 플랫폼 관리자는 「注册链接」에서 인원과 유효 기간을 제한한 가입 링크를 만들고, 「用户」에서 사용자를 승인·비활성화하거나 비밀번호를 재설정하며, 「工作区」에서 워크스페이스마다 쓸 기능과 멤버·계정 수 상한을 정합니다. 관리자에게는 워크스페이스의 소유자와 규모만 보이고 내용은 보이지 않습니다. 이메일 인증 코드로 주소를 확인하려면 `THINGPRISM_SMTP_HOST`, `THINGPRISM_SMTP_PORT`(기본 587), `THINGPRISM_SMTP_SECURITY`(기본 `starttls`, 또는 `ssl`, `none`), `THINGPRISM_SMTP_USERNAME`, `THINGPRISM_SMTP_PASSWORD`, `THINGPRISM_MAIL_FROM`으로 메일 발송을 설정합니다. 이 메일 설정은 가입 코드, 승인 알림, 테스트 메일에만 쓰입니다. 초대와 알림은 각 워크스페이스가 「设置 → 管理 → 发信邮箱」에서 설정한 메일 서버로 보냅니다. 유일한 슈퍼 관리자가 로그인할 수 없게 되면 `docker compose exec thingprism thingprism users reset-password <이메일> --stdin` 또는 `users set-role <이메일> superadmin`을 실행하세요.

### 내 컴퓨터 연결

OpenAI와 Claude 계정은 컨테이너가 아니라 각자의 컴퓨터에 있습니다.

1. 서버에서 「设置 → 电脑 → 连接电脑」(설정 → 컴퓨터 → 컴퓨터 연결)를 열고 링크를 복사합니다. 링크는 한 번만, 10분 동안 쓸 수 있습니다.
2. 내 컴퓨터에 [데스크톱 앱](#데스크톱-앱macos-windows-linux)을 설치하고 「设置 → 电脑 → 连接到服务器」(설정 → 컴퓨터 → 서버에 연결)에 붙여 넣습니다.

컴퓨터는 연결한 사람의 것입니다. 로그인 정보는 그 컴퓨터에 남고, 데스크톱 앱의 내 계정과 따로 보관됩니다. 컴퓨터가 서버에 접속하므로 공유기 설정은 필요 없습니다. 내 네트워크 밖의 서버에는 HTTPS가 필요합니다. 어느 쪽에서든 언제든지 연결을 끊을 수 있습니다.

### 0.0.x에서 업그레이드

0.0.x는 다른 제품(콘텐츠 작성과 게시)이었습니다. 업그레이드한 뒤에도 사용자, 워크스페이스, 멤버, 초대, 메일 서버 설정은 남습니다. 작품, 소재, 플랫폼 계정, 게시 기록, 모델 설정은 데이터베이스를 자동으로 백업한 뒤 삭제됩니다(PostgreSQL은 먼저 직접 백업하세요). 이전 제품을 계속 쓰려면 이미지를 `mqttsnet/thingprism:0.0.9`로 고정하세요. 이미 업그레이드했다면 그 백업으로 0.0.9로 돌아갈 수 있습니다. 방법은 [릴리스와 유지보수](docs/release-maintenance.md)를 참고하세요.

### 업그레이드

```bash
docker compose -f deploy/compose/compose.yaml pull
docker compose -f deploy/compose/compose.yaml up -d
```

새 버전이 시작될 때 마이그레이션이 실행됩니다. SQLite는 먼저 데이터베이스를 `/data/backups/`에 백업합니다. 0.0.x에서 올라오는 PostgreSQL도 마찬가지입니다. PostgreSQL의 이후 업그레이드는 그 전에 `pg_dump`나 `thingprism backup`(아래 참고)으로 백업하세요. 마이그레이션은 모두 끝나거나 아무것도 바꾸지 않습니다. 중간에 실패하거나 전원이 꺼져도 데이터베이스는 그대로이며, 로그에 원인과 해결 방법이 나옵니다. `docker run`으로 실행 중이라면 이미지를 받은 뒤 같은 볼륨으로 컨테이너를 다시 만드세요. 다운그레이드는 지원하지 않습니다. 더 새로운 버전이나 다른 브랜치의 빌드가 마이그레이션한 데이터베이스라면 서버는 시작하지 않고, 어떤 빌드가 마이그레이션했는지와 최신 백업 위치를 로그에 남긴 뒤 종료합니다. 매 릴리스 전에 공개한 모든 이미지에서의 업그레이드를 SQLite와 PostgreSQL에서 검증합니다. 자세한 내용은 [릴리스와 유지보수](docs/release-maintenance.md)를 참고하세요.

**백업과 복원**: `docker compose exec -T thingprism thingprism backup -o - > thingprism-backup.tar.gz`는 서버를 멈추지 않고 데이터베이스와 자동 생성된 서비스 키를 파일 하나로 저장합니다(SQLite와 PostgreSQL 모두 지원하며 서로 복원할 수 있습니다). 데이터가 없는 설치로 복원하려면 `docker compose stop thingprism` 후 `docker compose run --rm -T thingprism thingprism restore - < thingprism-backup.tar.gz`를 실행하고 `docker compose up -d`로 시작하세요. 구독 계정의 로그인은 들어 있지 않습니다. 각 컴퓨터에만 있으므로 다른 컴퓨터로 옮기면 한 번 다시 로그인하세요. 이 파일로 저장된 키와 비밀번호를 열 수 있으니 안전하게 보관하세요. 자세한 내용은 [릴리스와 유지보수](docs/release-maintenance.md)의 「备份与恢复」를 참고하세요.

### 데스크톱 앱(macOS, Windows, Linux)

[최신 릴리스](https://github.com/mqttsnet/thingprism/releases/latest)에서 사용하는 시스템에 맞는 설치 파일을 내려받으세요. macOS는 `.dmg`(Apple 실리콘 또는 Intel), Windows x64는 `-setup.exe` 또는 `.msi`, Linux x64와 arm64는 `.deb`, `.rpm`, `.AppImage`입니다. 내려받은 파일은 릴리스의 `SHA256SUMS.txt`로 검증할 수 있습니다. 설치 파일은 아직 코드 서명이 되어 있지 않아 처음 열 때 시스템이 한 번 막습니다.

- **macOS**: ThingPrism을 「응용 프로그램」으로 끌어다 놓고 엽니다. 앱을 확인할 수 없다는 메시지가 나오면 「완료」를 누르고, 「시스템 설정 → 개인정보 보호 및 보안」에서 아래로 내려 ThingPrism 옆의 「확인 없이 열기」를 선택하고, 메시지가 다시 나오면 「열기」를 누르세요. 처음 한 번만 필요합니다. 터미널에서 `xattr -dr com.apple.quarantine /Applications/ThingPrism.app`를 한 번 실행해도 됩니다. 처음 시작할 때는 macOS가 앱을 검사하느라 최대 1분 정도 걸릴 수 있습니다.
- **Windows**: SmartScreen 경고에서 「추가 정보 → 실행」을 선택하세요.
- **Linux**: `.AppImage`에는 FUSE 2(Ubuntu 24.04는 `libfuse2t64`, Ubuntu 22.04와 Debian은 `libfuse2`, Fedora는 `fuse-libs`)와 실행 권한(`chmod +x`)이 필요합니다. `.deb`와 `.rpm`은 필요한 것을 함께 설치합니다.

설치 파일을 직접 빌드하려면:

```bash
pnpm install
pnpm --filter @thingprism/desktop build
```

빌드 과정에서 서버와 웹 UI를 사이드카로 묶고, `apps/desktop/src-tauri/target/release/bundle/` 아래에 플랫폼별 설치 파일을 만듭니다. Rust 툴체인이 없다면 `make desktop-linux`로 Docker에서 Linux 패키지를 빌드할 수 있습니다. 자세한 내용은 [apps/desktop](apps/desktop/README.md)을 참고하세요.

### 개발

```bash
make dev       # API 핫 리로드 + Vite(http://127.0.0.1:5173, 설정 토큰: thingprism-dev)
make check     # 포맷, lint, 타입, 단위 테스트, OpenAPI 계약, 버전 일치
make test-pg   # PostgreSQL에서 백엔드 테스트 실행
make image && make smoke && make upgrade-release && make e2e   # 이미지 스모크 테스트, 공개된 이미지에서의 업그레이드, SQLite와 PostgreSQL에서 브라우저 테스트
```

`make help`로 모든 타깃을 확인할 수 있습니다.

## 프로젝트 구조

```
thingprism/
├── apps/
│   ├── web/                # 웹 UI(Vue 3, Naive UI). src/features/<name>/이 하나의 기능 영역
│   └── desktop/            # 서버를 사이드카로 실행하는 데스크톱 셸(Tauri 2)
├── server/
│   └── src/thingprism/
│       ├── core/           # 설정, 데이터베이스, ID, 오류, 보안, 마이그레이션
│       ├── modules/        # 도메인별 패키지: api, service, models, schemas
│       ├── runner/         # 컴퓨터에서 하는 일: 계정 공간, 로그인, 공식 도구 실행
│       ├── integrations/   # AI 제공사(회사마다 폴더 하나), 프록시, 모델 프로토콜, 도구 설정, 메일
│       └── migrations/     # Alembic(전진 전용)
├── contracts/              # 서버에서 생성한 OpenAPI 문서
├── e2e/                    # Docker 이미지 대상 Playwright 브라우저 테스트
├── deploy/
│   ├── docker/             # 실행 이미지
│   └── compose/            # 개인, 팀, 개발용 구성
├── docs/                   # 아키텍처 및 릴리스 문서(중국어)
└── scripts/                # 버전 동기화, 스모크 테스트, 업그레이드 리허설, 릴리스
```

## 문서

| 문서 | 내용 |
|------|------|
| [아키텍처](docs/architecture.md) | 실행 형태, 모듈, 계정과 프록시의 경계, 보안, 기술 스택, 로컬 검증 |
| [릴리스와 유지보수](docs/release-maintenance.md) | 이미지와 데스크톱 릴리스, 업그레이드, 백업, 복구 |

문서는 중국어로 작성되어 있습니다. 기여 규칙은 [AGENTS.md](AGENTS.md)와 [CONTRIBUTING.md](CONTRIBUTING.md)에 있습니다.

## 로드맵

| 버전 | 범위 | 상태 |
|------|------|------|
| 0.1 | 계정, 풀, 프록시, 작업, 대화, 게이트웨이, 스킬과 MCP, 사용량, 로그, 팀, 컴퓨터 연결. macOS, Windows, Linux 데스크톱 앱과 Docker | 현재 버전 |
| 이후 | 더 많은 공식 도구, 화면 없는 컴퓨터 연결, 휴대폰으로 컴퓨터 조작 | 개발 중 |

## 사용과 라이선스

ThingPrism은 [Apache License 2.0](LICENSE)으로 배포됩니다. 라이선스 조건에 따라 상업적 용도를 포함해 사용, 수정, 재배포할 수 있습니다.

본인이 소유하거나 사용 권한이 있는 계정만 사용하고 각 제공사의 약관을 지키세요. ThingPrism에는 지문 위조, 탐지 회피, CAPTCHA 풀이, 스크래핑 기능이 없으며 구독을 재판매하거나 공유하지 않습니다. 이런 기능을 추가하는 기여는 받지 않습니다. 제품 이름과 로고는 각 소유자의 것이며 ThingPrism은 그들과 제휴 관계가 아닙니다.

## Star 추이

<a href="https://star-history.com/#mqttsnet/thingprism&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=mqttsnet/thingprism&type=Date&theme=dark" />
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=mqttsnet/thingprism&type=Date" />
    <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=mqttsnet/thingprism&type=Date" />
  </picture>
</a>

## 기여자

<a href="https://github.com/mqttsnet/thingprism/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=mqttsnet/thingprism&max=100&columns=12" alt="Contributors" />
</a>

기여를 환영합니다. 풀 리퀘스트를 보내기 전에 [기여 가이드](CONTRIBUTING.md)를 읽어 주세요.

## 문의

- 버그 신고와 기능 제안: [GitHub Issues](https://github.com/mqttsnet/thingprism/issues)
- 풀 리퀘스트: [GitHub Pull Requests](https://github.com/mqttsnet/thingprism/pulls)
- 비즈니스 문의: [mqttsnet@163.com](mailto:mqttsnet@163.com)

버그 신고와 기능 제안은 GitHub Issues로만 받습니다.

## 관련 프로젝트

- [thinglinks](https://github.com/mqttsnet/thinglinks): MqttsNet 커뮤니티의 멀티 테넌트 클라우드 IoT 플랫폼

---

<div align="center">

Copyright &copy; 2026-present [MqttsNet](https://mqttsnet.com). [Apache License 2.0](LICENSE)으로 배포됩니다.

</div>
