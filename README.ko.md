<div align="center">

<a href="https://github.com/mqttsnet/thingprism">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img src="docs/images/logo.svg" alt="ThingPrism" width="360">
  </picture>
</a>

# ThingPrism

**셀프 호스팅 AI 운영 자동화 플랫폼: AI 작업과 MCP · 계정 격리 · 콘텐츠 제작과 배포 · 사용자, 워크스페이스와 권한**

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
> ThingPrism 0.0.9은 프리뷰 버전입니다. M0~M5는 1.0 릴리스를 제외하고 완료되었습니다. 샤오훙수(RED), 더우인(Douyin), 콰이서우(Kuaishou), 셴위(Xianyu) 발행은 모의 플랫폼 페이지에서 검증했지만 실제 플랫폼 계정으로는 아직 검증하지 않았습니다. Instagram, Facebook, Threads, X, LinkedIn, TikTok, YouTube, Pinterest, Bluesky는 공식 API로 발행하며 모의 API에서만 검증했고 실제 플랫폼에서는 아직 검증하지 않았습니다. 백업을 해 두고, 아직 운영 데이터에는 사용하지 마세요.

## 소개

ThingPrism은 팀이 여러 플랫폼에서 반복하는 운영 업무를 AI 작업과 자동화에 맡기고, 사람은 승인과 확인, 인수를 맡는 셀프 호스팅 플랫폼입니다. 사용자와 가입, 워크스페이스(팀마다 데이터 분리), 역할과 권한, 독립된 환경을 가진 플랫폼 계정, AI 작업과 MCP는 모든 모듈이 함께 쓰는 기반이며, 각 워크스페이스가 어떤 모듈을 쓸지는 플랫폼 관리자가 정합니다. 첫 번째 모듈은 콘텐츠 제작과 배포로, 여러 플랫폼에 이미지와 글을 함께 발행하는 개인과 팀을 위한 것입니다.

**지원 플랫폼**(각 플랫폼의 웹 버전으로 발행):

![Xiaohongshu](https://img.shields.io/badge/%E5%B0%8F%E7%BA%A2%E4%B9%A6-FF2442?style=for-the-badge&logo=xiaohongshu&logoColor=white) ![Douyin](https://img.shields.io/badge/%E6%8A%96%E9%9F%B3-000000?style=for-the-badge&logo=tiktok&logoColor=white) ![Kuaishou](https://img.shields.io/badge/%E5%BF%AB%E6%89%8B-FF4906?style=for-the-badge&logo=kuaishou&logoColor=white) ![Xianyu](https://img.shields.io/badge/%E9%97%B2%E9%B1%BC-FFE60F?style=for-the-badge)

**해외 플랫폼**(각 플랫폼의 공식 API로 발행, 브라우저 불필요):

![Instagram](https://img.shields.io/badge/Instagram-E4405F?style=for-the-badge&logo=instagram&logoColor=white) ![Facebook](https://img.shields.io/badge/Facebook-0866FF?style=for-the-badge&logo=facebook&logoColor=white) ![Threads](https://img.shields.io/badge/Threads-000000?style=for-the-badge&logo=threads&logoColor=white) ![X](https://img.shields.io/badge/X-000000?style=for-the-badge&logo=x&logoColor=white) ![LinkedIn](https://img.shields.io/badge/LinkedIn-0A66C2?style=for-the-badge&logo=linkedin&logoColor=white) ![TikTok](https://img.shields.io/badge/TikTok-000000?style=for-the-badge&logo=tiktok&logoColor=white) ![YouTube](https://img.shields.io/badge/YouTube-FF0000?style=for-the-badge&logo=youtube&logoColor=white) ![Pinterest](https://img.shields.io/badge/Pinterest-BD081C?style=for-the-badge&logo=pinterest&logoColor=white) ![Bluesky](https://img.shields.io/badge/Bluesky-0285FF?style=for-the-badge&logo=bluesky&logoColor=white)

각 콘텐츠는 하나의 **작품**입니다. 작품을 쓰고 고치면 저장한 리비전이 모두 남습니다. 하나의 원본에서 플랫폼마다 **플랫폼별 원고**를 파생하고, 해당 플랫폼의 항목과 제한에 맞는지 검사합니다. 플랫폼별 원고는 **플랫폼 계정**으로 발행합니다. 웹 버전으로 발행하는 플랫폼은 계정마다 전용 브라우저 환경과 프록시가 있으며, **실행 노드**(서버 자체 또는 다른 컴퓨터)에서 동작합니다. 해외 플랫폼 계정은 한 번 승인하면 서버가 공식 API로 발행합니다. 로그인과 인증은 항상 사람이 하며, 같은 내용이 두 번 제출되지 않습니다.

작성 단계에는 플랫폼 계정, AI 모델, 인터넷 연결이 필요하지 않습니다. ThingPrism은 개인용으로는 SQLite, 팀용으로는 PostgreSQL과 함께 단일 Docker 컨테이너로 실행하거나, macOS·Windows·Linux 데스크톱 앱으로 실행할 수 있습니다.

## 스크린샷

Docker 이미지와 가상의 데이터로 캡처했습니다(`make screenshots`).

<p align="center"><img src="docs/images/screenshots/workbench.png" alt="워크벤치" width="100%"><br><sub>워크벤치: 처리할 일, 주요 숫자, 다음 게시물</sub></p>

<table>
  <tr>
    <td width="50%"><img src="docs/images/screenshots/editor.png" alt="편집기" width="100%"><br><sub>마스터 원고 작성</sub></td>
    <td width="50%"><img src="docs/images/screenshots/variant.png" alt="플랫폼 원고" width="100%"><br><sub>샤오훙수 원고: 게시 전 점검과 휴대폰 미리보기</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/screenshots/accounts.png" alt="계정" width="100%"><br><sub>플랫폼 계정</sub></td>
    <td width="50%"><img src="docs/images/screenshots/calendar.png" alt="캘린더" width="100%"><br><sub>예약 캘린더</sub></td>
  </tr>
</table>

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
  WORKER -- 공식 API --> OVERSEAS(["해외 플랫폼"])
```

모든 역할은 하나의 이미지로 실행됩니다. 기본 명령인 `thingprism all`은 API와 웹 UI 제공, 예약 처리, 내장 실행 노드를 하나의 프로세스에서 실행하며, 개인 모드·팀 모드·데스크톱 앱 모두 이것으로 시작합니다. `thingprism runner`는 다른 컴퓨터에서 실행 노드를 실행합니다. 실행 노드는 서버로 먼저 연결하므로 NAT 뒤에 두어도 됩니다. 자세한 내용은 [아키텍처](docs/architecture.md)(중국어)를 참고하세요.

## 주요 기능

| 기능 | 설명 |
|------|------|
| **작품과 리비전** | 이미지가 포함된 리치 텍스트 편집기. 편집 중인 초안은 여러 창의 충돌을 감지하고, 저장된 리비전은 변경되지 않으며 기록에서 복원할 수 있습니다 |
| **에셋과 내보내기** | 콘텐츠 주소 기반 이미지 라이브러리. 참조 중인 에셋은 삭제되지 않습니다. 오프라인 HTML, Markdown, 일반 텍스트로 내보내기 |
| **AI 지원** | OpenAI 호환 모델로 개요와 초안 작성, 선택 영역 다시 쓰기. 출력은 먼저 제안이 되며, 수락하기 전에는 원고가 바뀌지 않습니다 |
| **AI 작업** | 할 일을 한 문장으로 말하면 AI가 ThingPrism의 기능으로 처리합니다: 조회, 원고 작성, 플랫폼 버전 생성, 로그인 확인, 게시 예약. 단계마다 보여 주며, 게시는 항상 승인을 기다리고 원고 변경은 제안으로 옵니다. 매일·매주 예약 실행과 템플릿을 제공합니다 |
| **MCP 서버** | Claude Code, Claude Desktop, Cursor 등 MCP 클라이언트가 개인 액세스 토큰으로 같은 도구를 사용합니다. 권한은 읽기·수정·게시 중에서 고르며 본인 역할을 넘지 않고, 언제든 취소할 수 있습니다 |
| **해외 플랫폼** | Instagram, Facebook 페이지, Threads, X, LinkedIn, TikTok, YouTube, Pinterest, Bluesky에 공식 API로 발행합니다. 관리자가 각 플랫폼의 개발자 앱을 한 번 등록하고, 멤버는 플랫폼 페이지에서 계정을 승인합니다(Bluesky는 앱 비밀번호). 발행은 서버가 직접 하며 브라우저, 실행 노드, 프록시가 필요 없습니다. 토큰은 암호화해 저장하고 자동으로 갱신합니다 |
| **자료** | 웹 페이지, 메모, 문서(PDF, DOCX, Markdown)를 작품과 함께 저장하고 AI 컨텍스트로 활용. SearXNG 또는 Brave를 통한 웹 검색도 선택 가능 |
| **플랫폼별 원고** | 원본에서 플랫폼마다 원고를 파생하고, 플랫폼별 항목과 글자 수 제한 표시, 커버 자르기를 지원. 원본이 바뀌면 비교를 제안하며, 직접 수정한 내용을 덮어쓰지 않습니다 |
| **계정과 환경** | 계정마다 독립된 브라우저 프로필과 프록시. 한 계정에서는 한 번에 하나의 작업만 실행. 원격 화면으로 로그인하거나 넘겨받을 수 있으며 쿠키는 보이지 않습니다. 예약 발행 전에 로그인 상태를 자동으로 확인하고, 계정 상세에서 타임라인을 볼 수 있습니다 |
| **계정 일괄 관리** | 플랫폼, 상태, 태그, 담당자로 필터링. 여러 계정을 한 번에 변경, 일시 중지, 로그인 확인. 표에서 붙여넣거나 CSV 파일로 계정을 일괄 추가하고, 목록을 스프레드시트용으로 내보내기. 프록시를 한꺼번에 붙여넣고 출구 IP 확인 |
| **실행 노드** | 내장 실행 노드와 함께, 일회용 토큰으로 다른 컴퓨터를 추가할 수 있습니다. 각 노드는 자기 계정의 브라우저 프로필을 보관합니다 |
| **안전한 발행** | 발행 스냅샷 고정과 멱등 요청, 예약 캘린더. 결과를 알 수 없는 작업은 자동으로 재시도하지 않고 사람의 확인을 기다립니다 |
| **팀** | 워크스페이스와 다섯 가지 역할(소유자, 관리자, 운영, 편집, 읽기 전용). 초대 링크, 계정별 권한 부여, 작업 기록 |
| **이메일** | 관리자가 SMTP 메일함을 연결(QQ 메일, 163, Tencent Exmail, Alibaba Cloud, Gmail, Outlook 프리셋 제공). 초대를 메일로 보내고, 게시 실패·미확인, 로그인이 필요한 계정, 오프라인 실행 노드, 새 멤버를 짧은 요약 메일로 알립니다. 받을 알림은 각자 선택합니다 |
| **회고** | 작품·계정별 결과, 실패 사유와 조치 안내. 연결되지 않은 플랫폼 지표는 추정하지 않고 '미연결'로 표시 |
| **유지보수** | 민감 정보를 가린 진단 패키지, 백업과 복원(`thingprism backup` / `restore`), 마이그레이션 전 SQLite 자동 백업, 업그레이드 리허설, 이전 앱 데이터 읽기 전용 가져오기 |
| **배포** | linux/amd64, linux/arm64 Docker 이미지(SQLite 또는 PostgreSQL)와 macOS·Windows·Linux 데스크톱 앱 |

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

모델과 검색 서비스의 API Key는 서비스 키로 암호화해 저장합니다. `THINGPRISM_SECRET_KEY`(16자 이상)나 `THINGPRISM_SECRET_KEY_FILE`을 설정하지 않으면 `/data/secret-key`에 생성되므로 데이터 볼륨과 함께 백업하세요. 키가 바뀌면 관리자가 API Key를 다시 입력해야 합니다.

선택 사항: Google 또는 GitHub로 로그인할 수 있습니다. Google Cloud 콘솔에서 유형이 "웹 애플리케이션"인 OAuth 클라이언트를, 또는 GitHub에서 OAuth App을 만들고 콜백 URL로 `https://<호스트>/api/auth/oauth/google/callback`(GitHub는 `…/github/callback`)을 등록하세요. 그런 다음 `THINGPRISM_PUBLIC_URL=https://<호스트>`와 함께 `THINGPRISM_GOOGLE_CLIENT_ID`, `THINGPRISM_GOOGLE_CLIENT_SECRET` 또는 `THINGPRISM_GITHUB_CLIENT_ID`, `THINGPRISM_GITHUB_CLIENT_SECRET`을 설정합니다(GitHub Enterprise Server는 `THINGPRISM_GITHUB_URL`도 설정). 이 계정으로 사용자가 자동 생성되지는 않습니다. 인증된 이메일이 기존 사용자와 같으면 첫 로그인 때 연결되고, 그 밖의 경우에는 비밀번호로 로그인한 뒤 「设置 → 登录方式」에서 연결하세요.

선택 사항: 가입을 열 수 있습니다. 첫 관리자가 슈퍼 관리자입니다. 최초 설정 때, 그리고 이후 「设置 → 平台管理 → 注册与登录」에서 누가 가입할 수 있는지 고릅니다: 열지 않음(계정은 관리자가 만들고 멤버는 워크스페이스가 초대), 가입 링크가 있는 사람만, 또는 누구나(관리자 승인을 요구할 수 있음). 플랫폼 관리자는 「注册链接」에서 인원과 유효 기간을 제한한 가입 링크를 만들고, 「用户」에서 사용자를 승인·비활성화하거나 비밀번호를 재설정하며, 「工作区与功能」에서 워크스페이스마다 쓸 모듈과 멤버·플랫폼 계정 수 상한을 정합니다. 관리자에게는 워크스페이스의 소유자와 규모만 보이고 내용은 보이지 않습니다. 이메일 인증 코드로 주소를 확인하려면 `THINGPRISM_SMTP_HOST`, `THINGPRISM_SMTP_PORT`(기본 587), `THINGPRISM_SMTP_SECURITY`(기본 `starttls`, 또는 `ssl`, `none`), `THINGPRISM_SMTP_USERNAME`, `THINGPRISM_SMTP_PASSWORD`, `THINGPRISM_MAIL_FROM`으로 메일 발송을 설정합니다. 이 메일 설정은 가입 코드, 승인 알림, 테스트 메일에만 쓰입니다. 초대와 알림은 각 워크스페이스가 「设置 → 邮件服务」에서 설정한 메일 서버로 보냅니다. 유일한 슈퍼 관리자가 로그인할 수 없게 되면 `docker compose exec thingprism thingprism users reset-password <이메일> --stdin` 또는 `users set-role <이메일> superadmin`을 실행하세요.

### 다른 컴퓨터에서 실행 노드 실행

계정은 기본적으로 서버의 내장 실행 노드를 사용합니다. 일부 계정의 브라우저를 다른 컴퓨터에 두려면 '执行节点'(실행 노드) 페이지에서 노드를 추가하세요. 일회용 토큰과 실행 명령이 표시됩니다:

```bash
docker run -d --name thingprism-runner --restart unless-stopped -v thingprism-runner:/data mqttsnet/thingprism:latest thingprism runner --server https://thingprism.example.com --token tpr_...
```

실행 노드는 서버로 먼저 연결하므로 NAT 뒤에 두어도 됩니다. 실행 노드는 서버와 함께 업그레이드하세요. 양쪽은 같은 프로토콜 버전만 받아들입니다.

### 업그레이드

```bash
docker compose -f deploy/compose/compose.yaml pull
docker compose -f deploy/compose/compose.yaml up -d
```

새 버전이 시작될 때 마이그레이션이 실행됩니다. SQLite는 먼저 데이터베이스를 `/data/backups/`에 백업합니다. 소재 파일과 브라우저 환경까지 백업하려면, 또는 PostgreSQL을 쓴다면 업그레이드 전에 `thingprism backup`을 실행하세요(아래 참고). `docker run`으로 실행 중이라면 이미지를 받은 뒤 같은 볼륨으로 컨테이너를 다시 만드세요. 다운그레이드는 지원하지 않습니다. 더 새로운 버전이나 다른 브랜치의 빌드가 마이그레이션한 데이터베이스라면 서버는 시작하지 않고, 어떤 빌드가 마이그레이션했는지와 최신 백업 위치를 로그에 남긴 뒤 종료합니다. 매 릴리스 전에 직전 릴리스(SQLite와 PostgreSQL)와 그 이전에 공개한 모든 이미지에서의 업그레이드를 검증합니다. 자세한 내용은 [릴리스와 유지보수](docs/release-maintenance.md)를 참고하세요.

**백업과 복원**: `docker compose exec -T thingprism thingprism backup -o - > thingprism-backup.tar.gz`는 서버를 멈추지 않고 데이터베이스, 소재 파일, 이 컴퓨터의 브라우저 환경, 자동 생성된 서비스 키를 파일 하나로 저장합니다(SQLite와 PostgreSQL 모두 지원하며 서로 복원할 수 있습니다). 데이터가 없는 설치로 복원하려면 `docker compose stop thingprism` 후 `docker compose run --rm -T thingprism thingprism restore - < thingprism-backup.tar.gz`를 실행하고 `docker compose up -d`로 시작하세요. 이 파일로 저장된 비밀번호와 로그인 상태를 열 수 있으니 안전하게 보관하세요. 자세한 내용은 [릴리스와 유지보수](docs/release-maintenance.md)의 「备份与恢复」를 참고하세요.

### 데스크톱 앱(macOS, Windows, Linux)

[최신 릴리스](https://github.com/mqttsnet/thingprism/releases/latest)에서 사용하는 시스템에 맞는 설치 파일을 내려받으세요. macOS는 `.dmg`(Apple 실리콘 또는 Intel), Windows x64는 `-setup.exe` 또는 `.msi`, Linux x64와 arm64는 `.deb`, `.rpm`, `.AppImage`입니다. 내려받은 파일은 릴리스의 `SHA256SUMS.txt`로 검증할 수 있습니다. 설치 파일은 아직 코드 서명이 되어 있지 않아 처음 열 때 시스템이 한 번 막습니다.

- **macOS**: ThingPrism을 「응용 프로그램」으로 끌어다 놓고 엽니다. 앱을 확인할 수 없다는 메시지가 나오면 「완료」를 누르고, 「시스템 설정 → 개인정보 보호 및 보안」에서 ThingPrism 옆의 「확인 없이 열기」를 선택하세요. 터미널에서 `xattr -dr com.apple.quarantine /Applications/ThingPrism.app`를 한 번 실행해도 됩니다. 처음 시작할 때는 macOS가 앱을 검사하느라 최대 1분 정도 걸릴 수 있습니다.
- **Windows**: SmartScreen 경고에서 「추가 정보 → 실행」을 선택하세요.
- **Linux**: `.AppImage`에는 FUSE 2(Ubuntu 24.04는 `libfuse2t64`, Ubuntu 22.04와 Debian은 `libfuse2`, Fedora는 `fuse-libs`)와 실행 권한(`chmod +x`)이 필요합니다. `.deb`와 `.rpm`은 필요한 것을 함께 설치합니다.

설치 파일을 직접 빌드하려면:

```bash
pnpm install
pnpm --filter @thingprism/desktop build
```

빌드 과정에서 서버와 웹 UI를 사이드카로 묶고, `apps/desktop/src-tauri/target/release/bundle/` 아래에 플랫폼별 설치 파일을 만듭니다. Rust 툴체인이 없다면 `make desktop-linux`로 Docker에서 Linux 패키지를 빌드할 수 있습니다. 자세한 내용은 [apps/desktop](apps/desktop/README.md)을 참고하세요.

### 모바일 앱(iOS, Android)

Docker 버전과 데스크톱 앱이 서버이고, 모바일 앱은 껍데기일 뿐입니다. 서버에 연결해 서버가 `/m/`에서 제공하는 휴대폰용 화면을 보여 줍니다. 화면은 iOS 방식을 따르며(탭 바, 큰 제목, 그룹 목록, 라이트와 다크) 일상적인 작업만 담았습니다: 처리가 필요한 일, 작품 작성과 읽기(카메라나 앨범에서 이미지 추가), 나에게 권한이 있는 계정으로 게시, 확인을 기다리는 게시 처리, 계정 로그인 확인과 원격 브라우저 로그인, AI 작업 승인, 개인 설정. 나머지는 컴퓨터에서 합니다. 휴대폰 브라우저로 ThingPrism을 열어도 같은 화면이 나옵니다.

[최신 릴리스](https://github.com/mqttsnet/thingprism/releases/latest)에서 내려받은 뒤 다음 중 하나로 연결합니다.

- **QR 코드로 연결**: 컴퓨터에서 「设置 → 个人 → 手机 App」(설정 → 개인 → 모바일 앱)을 열고 휴대폰이 접속할 수 있는 주소를 고른 뒤, 앱(또는 휴대폰 카메라)으로 QR 코드를 스캔합니다. 연결과 로그인이 한 번에 끝납니다. 코드는 10분 동안 한 번만 유효하며, 페어링한 휴대폰은 로그인 기기 목록에 나타납니다.
- **주소와 비밀번호**: 서버 주소(도메인, LAN 주소, Tailscale 주소)를 입력하고 로그인합니다.

휴대폰이 서버에 접속할 수 있어야 합니다. 데스크톱 앱에서는 슈퍼 관리자가 같은 페이지에서 「允许手机连接」(휴대폰 연결 허용)을 켜면 서버가 컴퓨터의 네트워크에서 포트 8736(변경 가능)으로도 수신합니다. Docker는 LAN에서 쓸 때 시작 전에 `THINGPRISM_BIND=0.0.0.0`을 설정하세요. 밖에서는 Tailscale을 쓰거나 앞단에 Nginx와 HTTPS를 두고, 포트를 인터넷으로 포워딩하지 마세요. 설정 예시는 [배포와 접속](docs/deployment.md)(중국어)에 있습니다.

- **iOS**: `.ipa`는 서명되어 있지 않습니다. 설치 전에 휴대폰의 자체 서명 도구, AltStore나 Sideloadly와 Apple ID, 또는 직접 가진 인증서로 서명하세요.
- **Android**: `.apk`를 그대로 설치합니다(Android 8.0 이상). 요청이 나오면 브라우저나 파일 관리자의 앱 설치를 허용하세요.

직접 빌드하려면 [apps/mobile](apps/mobile/README.md)을 참고하세요.

### 개발

```bash
make dev       # API 핫 리로드 + Vite(http://127.0.0.1:5173, 설정 토큰: thingprism-dev)
make dev-mock  # 위와 같지만 계정 로그인과 발행이 모의 플랫폼 페이지로 연결됩니다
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
│       ├── runner/         # 실행 노드: 브라우저 환경, 로그인, 발행
│       ├── integrations/   # 브라우저, 플랫폼 연동, 프록시, 모델, 웹 읽기와 검색
│       └── migrations/     # Alembic(전진 전용)
├── contracts/              # 서버에서 생성한 OpenAPI 문서
├── e2e/                    # Docker 이미지 대상 Playwright 브라우저 테스트
├── tools/mock-platforms/   # 개발과 테스트용 모의 플랫폼 페이지
├── deploy/
│   ├── docker/             # 실행 이미지
│   └── compose/            # 개인, 팀, 개발용 구성
├── docs/                   # 아키텍처 및 릴리스 문서(중국어)
└── scripts/                # 버전 동기화, 스모크 테스트, 업그레이드 리허설, 브랜드 에셋
```

## 문서

| 문서 | 내용 |
|------|------|
| [아키텍처](docs/architecture.md) | 실행 형태, 프로세스, 실행 노드 프로토콜, 기술 스택, 로컬 검증 |
| [릴리스와 유지보수](docs/release-maintenance.md) | 이미지와 데스크톱 릴리스, 업그레이드, 백업, 복구 |

문서는 중국어로 작성되어 있습니다. 기여 규칙은 [AGENTS.md](AGENTS.md)와 [CONTRIBUTING.md](CONTRIBUTING.md)에 있습니다.

## 로드맵

| 마일스톤 | 범위 | 상태 |
|----------|------|------|
| M0 프로젝트 기반 | 모노레포, CI, 마이그레이션, OpenAPI 타입, 첫 관리자, 워크스페이스, Docker와 데스크톱 빌드 | 완료 |
| M1 작성 | 작품 라이브러리, 편집기, 초안과 리비전, 에셋, 내보내기 | 완료 |
| M2 AI와 자료 | 모델 설정, 개요와 초안, 다시 쓰기, 제안, 자료 | 완료 |
| M3 플랫폼별 원고 | 플랫폼 사양, 플랫폼별 원고, 커버 자르기, 플랫폼별 미리보기와 내보내기 | 완료 |
| M4 계정과 발행 | 멤버, 계정, 환경, 프록시, 실행 노드, 화면 넘겨받기, 스냅샷, 작업, 예약 발행 | 완료(모의 플랫폼) |
| M5 회고와 1.0 | 통계, 접수 정보, 기존 데이터 가져오기, 진단 정보 내보내기, 1.0 릴리스 | 1.0 릴리스 외 완료 |
| 계정 운영 | 일괄 변경, 프록시 일괄 가져오기, 로그인 확인, 계정 타임라인, 일괄 추가와 CSV 내보내기 | 완료(0.0.1) |
| AI 작업과 MCP | 도구를 호출하는 AI 작업(승인, 추가 요청, 예약 실행, 템플릿), 개인 액세스 토큰을 쓰는 MCP 서버 | 완료(0.0.1) |
| 해외 플랫폼 | 9개 플랫폼을 공식 API로: 개발자 앱, OAuth와 앱 비밀번호 승인, 토큰 갱신, 서버에서 발행 | 완료(모의 API) |
| 다음 단계 | 실제 플랫폼 계정으로 발행 검증, 1.0 릴리스 | 계획 |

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
