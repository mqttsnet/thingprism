<div align="center">

<a href="https://github.com/mqttsnet/thingprism">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img src="docs/images/logo.svg" alt="ThingPrism" width="360">
  </picture>
</a>

# ThingPrism 콘텐츠 운영 워크벤치

**셀프 호스팅 콘텐츠 운영 워크벤치: 작품과 리비전 · 플랫폼별 원고 · 계정 격리 · 중복 발행 방지**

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
[![Docs](https://img.shields.io/badge/Docs-Product%20Blueprint-2EA44F?style=for-the-badge)](docs/product-blueprint.md)

</div>

---

> [!NOTE]
> ThingPrism은 초기 개발 단계입니다. M0~M2(배포, 로그인과 워크스페이스, 편집기·리비전·에셋·내보내기, AI 지원과 자료)가 완료되었습니다. 플랫폼별 원고는 M3에서 제공됩니다. 아직 운영 데이터에는 사용하지 마세요.

## 소개

ThingPrism은 여러 플랫폼에 이미지와 글을 함께 발행하는 개인과 소규모 팀을 위한 셀프 호스팅 워크벤치입니다.

각 콘텐츠는 하나의 **작품**입니다. 작품을 쓰고 고치면 저장한 리비전이 모두 남습니다. 하나의 원본에서 플랫폼마다 **플랫폼별 원고**를 파생하고, 각 원고는 해당 플랫폼 계정으로 발행합니다. 계정마다 독립된 브라우저 환경에서 전용 프록시를 거쳐 동작하며, 같은 내용이 두 번 제출되지 않습니다.

작성 단계에는 플랫폼 계정, AI 모델, 인터넷 연결이 필요하지 않습니다. ThingPrism은 개인용으로는 SQLite, 팀용으로는 PostgreSQL과 함께 단일 Docker 컨테이너로 실행하거나, macOS·Windows·Linux 데스크톱 앱으로 실행할 수 있습니다.

## 아키텍처

```mermaid
flowchart LR
  subgraph 클라이언트
    WEB["웹 UI<br/>Vue 3"]
    DESK["데스크톱 앱<br/>Tauri 2"]
  end
  subgraph Server["ThingPrism 서버 · Python"]
    API["api<br/>FastAPI"]
    WORKER["worker<br/>작업과 예약"]
    RUNNER["runner<br/>브라우저 환경"]
  end
  DB[("SQLite / PostgreSQL")]
  BLOB[("파일 저장소")]
  WEB --> API
  DESK --> API
  API --> DB
  API --> BLOB
  WORKER --> DB
  RUNNER -- 리스 --> API
  RUNNER -- 계정별 프록시 --> PLATFORMS(["콘텐츠 플랫폼"])
```

모든 역할은 하나의 이미지로 실행됩니다. 개인 모드와 데스크톱 앱은 모든 역할을 하나의 프로세스에서 실행합니다(`thingprism all`). 팀 모드에서는 `api`를 수평 확장하고 `runner` 노드를 서버나 팀원 PC에 둘 수 있습니다. `worker`는 예약 작업과 함께, `runner`는 발행 기능과 함께 M4에서 제공됩니다. 자세한 내용은 [아키텍처](docs/architecture.md)(중국어)를 참고하세요.

## 주요 기능

| 기능 | 설명 | 마일스톤 |
|------|------|----------|
| **작품과 리비전** | 이미지가 포함된 리치 텍스트 편집기. 편집 중인 초안은 여러 창의 충돌을 감지하고, 저장된 리비전은 변경되지 않습니다 | M1 |
| **에셋과 내보내기** | 콘텐츠 주소 기반 이미지 라이브러리. 참조 중인 에셋은 삭제되지 않습니다. 오프라인 HTML, Markdown, 일반 텍스트로 내보내기 | M1 |
| **AI 지원** | OpenAI 호환 모델로 개요와 초안 작성, 선택 영역 다시 쓰기. 제안은 확인을 거친 뒤에 리비전이 됩니다 | M2 |
| **자료** | 발췌와 메모를 작품과 함께 저장하고 AI 컨텍스트로 활용 | M2 |
| **플랫폼별 원고** | 원본에서 플랫폼마다 원고를 파생. 원본이 바뀌면 비교를 제안하며, 직접 수정한 내용을 덮어쓰지 않습니다 | M3 |
| **계정, 환경, 프록시** | 계정마다 독립된 브라우저 환경과 프록시. 한 계정에서는 한 번에 하나의 작업만 실행. 팀원은 쿠키를 보지 않고 화면을 넘겨받을 수 있습니다 | M4 |
| **안전한 발행** | 발행 스냅샷 고정과 멱등 요청. 결과를 알 수 없는 작업은 자동으로 재시도하지 않고 사람의 확인을 기다립니다 | M4 |
| **팀** | 워크스페이스와 다섯 가지 역할(소유자, 관리자, 운영, 편집, 읽기 전용). 멤버 관리와 감사 로그 | M0 / M4 |
| **회고** | 발행 기록, 접수 정보, 실패 사유, 통계. 기존 데이터 가져오기 | M5 |
| **배포** | Docker(SQLite 또는 PostgreSQL)와 macOS·Windows·Linux 데스크톱 앱 | M0 |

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

### 개인 모드(Docker + SQLite)

```bash
git clone https://github.com/mqttsnet/thingprism.git
cd thingprism
make image    # thingprism:local 빌드
make up       # deploy/compose/compose.yaml 실행
docker compose -f deploy/compose/compose.yaml exec thingprism cat /data/setup-token
```

<http://127.0.0.1:8736>에 접속해 설정 토큰으로 첫 번째 관리자를 만듭니다. 데이터는 `thingprism-data` 볼륨에 저장됩니다. 직접 빌드하지 않으려면 `make image`를 건너뛰고 `docker compose -f deploy/compose/compose.yaml up -d`를 실행하세요. Docker Hub에서 미리 빌드된 이미지 [`mqttsnet/thingprism`](https://hub.docker.com/r/mqttsnet/thingprism)(linux/amd64, linux/arm64)을 내려받습니다.

### 팀 모드(Docker + PostgreSQL)

```bash
export THINGPRISM_DB_PASSWORD='choose-a-strong-password'
THINGPRISM_IMAGE=thingprism:local docker compose -f deploy/compose/compose.team.yaml up -d
```

서비스는 기본적으로 `127.0.0.1:8736`에서만 수신합니다. 다른 컴퓨터에서 접속하려면 앞단에 HTTPS 리버스 프록시를 두고 `THINGPRISM_BIND=0.0.0.0`과 `THINGPRISM_COOKIE_SECURE=true`를 설정하세요.

모델과 검색 서비스의 API Key는 서비스 키로 암호화해 저장합니다. `THINGPRISM_SECRET_KEY`(16자 이상)나 `THINGPRISM_SECRET_KEY_FILE`을 설정하지 않으면 `/data/secret-key`에 생성되므로 데이터 볼륨과 함께 백업하세요. 키가 바뀌면 관리자가 API Key를 다시 입력해야 합니다.

선택 사항: Google 또는 GitHub로 로그인할 수 있습니다. Google Cloud 콘솔에서 유형이 "웹 애플리케이션"인 OAuth 클라이언트를, 또는 GitHub에서 OAuth App을 만들고 콜백 URL로 `https://<호스트>/api/auth/oauth/google/callback`(GitHub는 `…/github/callback`)을 등록하세요. 그런 다음 `THINGPRISM_PUBLIC_URL=https://<호스트>`와 함께 `THINGPRISM_GOOGLE_CLIENT_ID`, `THINGPRISM_GOOGLE_CLIENT_SECRET` 또는 `THINGPRISM_GITHUB_CLIENT_ID`, `THINGPRISM_GITHUB_CLIENT_SECRET`을 설정합니다(GitHub Enterprise Server는 `THINGPRISM_GITHUB_URL`도 설정). 이 계정으로 사용자가 자동 생성되지는 않습니다. 인증된 이메일이 기존 사용자와 같으면 첫 로그인 때 연결되고, 그 밖의 경우에는 비밀번호로 로그인한 뒤 「账号与登录」에서 연결하세요.

선택 사항: 이메일 인증 코드로 가입을 열 수 있습니다. 메일 발송은 `THINGPRISM_SMTP_HOST`, `THINGPRISM_SMTP_PORT`(기본 587), `THINGPRISM_SMTP_SECURITY`(기본 `starttls`, 또는 `ssl`, `none`), `THINGPRISM_SMTP_USERNAME`, `THINGPRISM_SMTP_PASSWORD`, `THINGPRISM_MAIL_FROM`으로 설정합니다. 첫 관리자가 슈퍼 관리자입니다. 「系统管理 → 注册与登录」에서 테스트 메일을 보내고, 가입을 열고, 이메일 도메인을 제한할 수 있습니다. 새 사용자는 자기 워크스페이스를 받습니다. 「系统管理 → 用户」에서 사용자 생성과 비활성화, 비밀번호 재설정, 슈퍼 관리자 지정을 할 수 있습니다.

### 데스크톱 앱(macOS, Windows, Linux)

```bash
pnpm install
pnpm --filter @thingprism/desktop build
```

빌드 과정에서 서버와 웹 UI를 사이드카로 묶고, `apps/desktop/src-tauri/target/release/bundle/` 아래에 플랫폼별 설치 파일을 만듭니다. Rust 툴체인이 없다면 `make desktop-linux`로 Docker에서 Linux 패키지를 빌드할 수 있습니다. 데스크톱 빌드는 아직 코드 서명이 되어 있지 않습니다. 자세한 내용은 [apps/desktop](apps/desktop/README.md)을 참고하세요.

### 개발

```bash
make dev      # API 핫 리로드 + Vite(http://127.0.0.1:5173, 설정 토큰: thingprism-dev)
make check    # 포맷, lint, 타입, 단위 테스트, OpenAPI 계약, 버전 일치
make test-pg  # PostgreSQL에서 백엔드 테스트 실행
make image && make smoke && make e2e   # 이미지 스모크 테스트 후 SQLite와 PostgreSQL에서 브라우저 테스트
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
│       └── migrations/     # Alembic(전진 전용)
├── contracts/              # 서버에서 생성한 OpenAPI 문서
├── e2e/                    # Docker 이미지 대상 Playwright 브라우저 테스트
├── deploy/
│   ├── docker/             # 실행 이미지
│   └── compose/            # 개인, 팀, 개발용 구성
├── docs/                   # 제품 및 설계 문서(중국어)
└── scripts/                # 버전 동기화, 스모크 테스트, 브랜드 에셋
```

## 문서

| 문서 | 내용 |
|------|------|
| [제품 청사진](docs/product-blueprint.md) | 범위, 도메인 모델, 저장소 구조, 마일스톤 |
| [아키텍처](docs/architecture.md) | 실행 형태, 프로세스, 기술 스택, 로컬 검증 |
| [릴리스와 유지보수](docs/release-maintenance.md) | 이미지와 데스크톱 릴리스, 업그레이드, 복구 |
| [설계 검토](docs/design-review.md) | 결정 사항과 그 이유 |
| [개발 인수인계](docs/claude-handoff.md) | 마일스톤 작업과 인수 기준 |

문서는 중국어로 작성되어 있습니다. 기여 규칙은 [AGENTS.md](AGENTS.md)와 [CONTRIBUTING.md](CONTRIBUTING.md)에 있습니다.

## 로드맵

| 마일스톤 | 범위 | 상태 |
|----------|------|------|
| M0 프로젝트 기반 | 모노레포, CI, 마이그레이션, OpenAPI 타입, 첫 관리자, 워크스페이스, Docker와 데스크톱 빌드 | 완료 |
| M1 작성 | 작품 라이브러리, 편집기, 초안과 리비전, 에셋, 내보내기 | 완료 |
| M2 AI와 자료 | 모델 설정, 개요와 초안, 다시 쓰기, 제안, 자료 | 완료 |
| M3 플랫폼별 원고 | 플랫폼 사양, 플랫폼별 원고, 커버 자르기, 플랫폼별 미리보기와 내보내기 | 다음 단계 |
| M4 계정과 발행 | 멤버, 계정, 환경, 프록시, 실행 노드, 화면 넘겨받기, 스냅샷, 작업, 예약 발행 | 계획 |
| M5 회고와 1.0 | 통계, 접수 정보, 기존 데이터 가져오기, 진단 정보 내보내기, 1.0 릴리스 | 계획 |

단계별 인수 기준은 [제품 청사진](docs/product-blueprint.md#5-分期与验收)을 참고하세요.

## 사용과 라이선스

ThingPrism은 [Apache License 2.0](LICENSE)으로 배포됩니다. 라이선스 조건에 따라 상업적 용도를 포함해 사용, 수정, 재배포할 수 있습니다.

ThingPrism은 본인이 소유하거나 운영 권한을 받은 계정에서만 사용하고, 각 플랫폼의 서비스 약관을 지켜 주세요. ThingPrism에는 핑거프린트 위장, 탐지 회피, CAPTCHA 우회, 플랫폼 스크래핑 기능이 없으며, 이러한 기능을 추가하는 기여도 받지 않습니다. 로그인과 인증은 항상 사람이 직접 처리합니다.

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
