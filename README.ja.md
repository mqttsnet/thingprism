<div align="center">

<a href="https://github.com/mqttsnet/thingprism">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img src="docs/images/logo.svg" alt="ThingPrism" width="360">
  </picture>
</a>

# ThingPrism コンテンツ運用ワークベンチ

**セルフホスト型コンテンツ運用ワークベンチ：作品と版管理 · プラットフォーム別原稿 · アカウント分離 · 重複投稿防止**

[English](README.md) | [简体中文](README.zh-CN.md) | 日本語 | [한국어](README.ko.md)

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
> ThingPrism は開発初期段階です。M0〜M2（デプロイ、ログインとワークスペース、エディタ・版・素材・エクスポート、AI 支援と資料）は完了しています。プラットフォーム別原稿は M3 で提供予定です。現時点では本番データに使用しないでください。

## 概要

ThingPrism は、複数のプラットフォームで画像付きの記事を発信する個人や小規模チーム向けの、セルフホスト型ワークベンチです。

コンテンツはひとつひとつが**作品**です。作品を執筆・修正すると、保存した版はすべて残ります。ひとつの原稿から、プラットフォームごとに**プラットフォーム別原稿**を派生させ、それぞれを担当するアカウントから投稿します。各アカウントは独立したブラウザ環境で動作し、専用のプロキシを経由します。同じ内容が二重に投稿されることはありません。

執筆にはプラットフォームのアカウントも AI モデルもインターネット接続も必要ありません。ThingPrism は、個人なら SQLite、チームなら PostgreSQL と組み合わせた単一の Docker コンテナとして、または macOS・Windows・Linux のデスクトップアプリとして動作します。

## システム構成

```mermaid
flowchart LR
  subgraph クライアント
    WEB["Web UI<br/>Vue 3"]
    DESK["デスクトップアプリ<br/>Tauri 2"]
  end
  subgraph Server["ThingPrism サーバー · Python"]
    API["api<br/>FastAPI"]
    WORKER["worker<br/>ジョブとスケジュール"]
    RUNNER["runner<br/>ブラウザ環境"]
  end
  DB[("SQLite / PostgreSQL")]
  BLOB[("ファイルストレージ")]
  WEB --> API
  DESK --> API
  API --> DB
  API --> BLOB
  WORKER --> DB
  RUNNER -- リース --> API
  RUNNER -- アカウント専用プロキシ --> PLATFORMS(["コンテンツプラットフォーム"])
```

すべてのロールをひとつのイメージで実行します。個人モードとデスクトップアプリでは、全ロールをひとつのプロセスで動かします（`thingprism all`）。チームモードでは `api` をスケールアウトし、`runner` ノードをサーバーやメンバーの PC に配置できます。`worker` は予約ジョブとともに、`runner` は投稿機能とともに M4 で提供されます。詳しくは[アーキテクチャ](docs/architecture.md)（中国語）を参照してください。

## 主な機能

| 機能 | 説明 | マイルストーン |
|------|------|----------------|
| **作品と版管理** | 画像付きリッチテキストエディタ。編集中の下書きは複数ウィンドウでの競合を検出し、保存した版は変更されません | M1 |
| **素材とエクスポート** | コンテンツアドレス方式の画像ライブラリ。参照中の素材は削除されません。オフライン HTML・Markdown・プレーンテキストへの書き出し | M1 |
| **AI 支援** | OpenAI 互換の任意のモデルで、構成案や初稿の作成、選択範囲の書き換え。提案は確認してから版として保存されます | M2 |
| **資料** | 抜粋やメモを作品とともに保存し、AI のコンテキストとして利用 | M2 |
| **プラットフォーム別原稿** | 原稿からプラットフォームごとの原稿を派生。原稿が更新されると差分を提示し、手動の修正を上書きしません | M3 |
| **アカウント・環境・プロキシ** | アカウントごとに独立したブラウザ環境とプロキシ。同じアカウントの操作は同時にひとつだけ。メンバーは Cookie を見ずに画面を引き継げます | M4 |
| **安全な投稿** | 投稿スナップショットの固定と冪等なリクエスト。結果が不明なジョブは自動で再試行せず、人の確認を待ちます | M4 |
| **チーム** | ワークスペースと 5 つのロール（オーナー、管理者、運用、編集、閲覧）。メンバー管理と監査ログ | M0 / M4 |
| **振り返り** | 投稿記録、受領情報、失敗理由、統計。旧データのインポート | M5 |
| **デプロイ** | Docker（SQLite または PostgreSQL）と、macOS・Windows・Linux 向けデスクトップアプリ | M0 |

## 技術スタック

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

## クイックスタート

### 動作要件

| コンポーネント | バージョン | 用途 |
|----------------|------------|------|
| Docker | 24 以上、Compose v2 | ThingPrism の実行、開発、E2E テスト |
| Node.js | 22 または 24（corepack 付き） | フロントエンド開発、デスクトップビルド |
| uv | 0.13 以上 | 任意。未インストールの場合、バックエンドのコマンドは開発コンテナ内で実行されます |
| Rust | stable | デスクトップビルドのみ |

### 個人モード（Docker + SQLite）

```bash
git clone https://github.com/mqttsnet/thingprism.git
cd thingprism
make image    # thingprism:local をビルド
make up       # deploy/compose/compose.yaml を起動
docker compose -f deploy/compose/compose.yaml exec thingprism cat /data/setup-token
```

<http://127.0.0.1:8736> を開き、セットアップトークンを使って最初の管理者を作成します。データは `thingprism-data` ボリュームに保存されます。自分でビルドしない場合は `make image` を省いて `docker compose -f deploy/compose/compose.yaml up -d` を実行すると、Docker Hub からビルド済みイメージ [`mqttsnet/thingprism`](https://hub.docker.com/r/mqttsnet/thingprism)（linux/amd64・linux/arm64）を取得します。

### チームモード（Docker + PostgreSQL）

```bash
export THINGPRISM_DB_PASSWORD='choose-a-strong-password'
THINGPRISM_IMAGE=thingprism:local docker compose -f deploy/compose/compose.team.yaml up -d
```

サービスは既定で `127.0.0.1:8736` のみで待ち受けます。他のマシンから利用する場合は、HTTPS リバースプロキシを前段に置き、`THINGPRISM_BIND=0.0.0.0` と `THINGPRISM_COOKIE_SECURE=true` を設定してください。

モデルと検索サービスの API Key はサービス鍵で暗号化して保存されます。`THINGPRISM_SECRET_KEY`（16 文字以上）も `THINGPRISM_SECRET_KEY_FILE` も設定しない場合は `/data/secret-key` に生成されるので、データボリュームと一緒にバックアップしてください。鍵が変わると、管理者が API Key を入力し直す必要があります。

任意：Google または GitHub でログインできます。Google Cloud コンソールで種類「ウェブ アプリケーション」の OAuth クライアントを、または GitHub で OAuth App を作成し、コールバック URL に `https://<ホスト名>/api/auth/oauth/google/callback`（GitHub は `…/github/callback`）を登録します。そのうえで `THINGPRISM_PUBLIC_URL=https://<ホスト名>` と、`THINGPRISM_GOOGLE_CLIENT_ID` と `THINGPRISM_GOOGLE_CLIENT_SECRET`、または `THINGPRISM_GITHUB_CLIENT_ID` と `THINGPRISM_GITHUB_CLIENT_SECRET` を設定します（GitHub Enterprise Server では `THINGPRISM_GITHUB_URL` も）。これらのアカウントからユーザーが自動作成されることはありません。確認済みメールアドレスが既存ユーザーと一致すれば初回ログイン時に連携され、それ以外はパスワードでログインしてから「账号与登录」で連携します。

任意：メール認証コードによる新規登録を開放できます。送信メールは `THINGPRISM_SMTP_HOST`、`THINGPRISM_SMTP_PORT`（既定 587）、`THINGPRISM_SMTP_SECURITY`（既定 `starttls`、ほかに `ssl` または `none`）、`THINGPRISM_SMTP_USERNAME`、`THINGPRISM_SMTP_PASSWORD`、`THINGPRISM_MAIL_FROM` で設定します。最初の管理者がスーパー管理者です。「系统管理 → 注册与登录」でテストメールを送り、登録を開放し、メールドメインを限定できます。新しいユーザーには専用のワークスペースが作られます。「系统管理 → 用户」では、ユーザーの作成と停止、パスワードのリセット、スーパー管理者の付与ができます。

### デスクトップアプリ（macOS・Windows・Linux）

```bash
pnpm install
pnpm --filter @thingprism/desktop build
```

ビルドではサーバーと Web UI をサイドカーにまとめ、`apps/desktop/src-tauri/target/release/bundle/` に各プラットフォーム向けのインストーラーを生成します。Rust ツールチェーンがない環境では、`make desktop-linux` で Docker を使って Linux パッケージをビルドできます。デスクトップ版にはまだコード署名がありません。詳しくは [apps/desktop](apps/desktop/README.md) を参照してください。

### 開発

```bash
make dev      # API のホットリロード + Vite（http://127.0.0.1:5173、セットアップトークン：thingprism-dev）
make check    # フォーマット、lint、型、ユニットテスト、OpenAPI 契約、バージョン整合性
make test-pg  # PostgreSQL でバックエンドテストを実行
make image && make smoke && make e2e   # イメージのスモークテスト後、SQLite と PostgreSQL でブラウザテスト
```

`make help` ですべてのターゲットを確認できます。

## プロジェクト構成

```
thingprism/
├── apps/
│   ├── web/                # Web UI（Vue 3、Naive UI）。src/features/<name>/ がひとつの機能領域
│   └── desktop/            # サーバーをサイドカーとして起動するデスクトップシェル（Tauri 2）
├── server/
│   └── src/thingprism/
│       ├── core/           # 設定、データベース、ID、エラー、セキュリティ、マイグレーション
│       ├── modules/        # ドメインごとのパッケージ：api、service、models、schemas
│       └── migrations/     # Alembic（前進のみ）
├── contracts/              # サーバーから生成した OpenAPI ドキュメント
├── e2e/                    # Docker イメージに対する Playwright ブラウザテスト
├── deploy/
│   ├── docker/             # 実行イメージ
│   └── compose/            # 個人・チーム・開発用の構成
├── docs/                   # 製品・設計ドキュメント（中国語）
└── scripts/                # バージョン同期、スモークテスト、ブランド素材
```

## ドキュメント

| ドキュメント | 内容 |
|--------------|------|
| [製品ブループリント](docs/product-blueprint.md) | スコープ、ドメインモデル、リポジトリ構成、マイルストーン |
| [アーキテクチャ](docs/architecture.md) | 実行形態、プロセス、技術スタック、ローカル検証 |
| [リリースと保守](docs/release-maintenance.md) | イメージとデスクトップ版のリリース、アップグレード、復旧 |
| [設計レビュー](docs/design-review.md) | 判断とその理由 |
| [開発引き継ぎ](docs/claude-handoff.md) | マイルストーンのタスクと受け入れ基準 |

ドキュメントは中国語で書かれています。コントリビューター向けの規約は [AGENTS.md](AGENTS.md) と [CONTRIBUTING.md](CONTRIBUTING.md) にあります。

## ロードマップ

| マイルストーン | 範囲 | 状態 |
|----------------|------|------|
| M0 プロジェクト基盤 | モノレポ、CI、マイグレーション、OpenAPI 型、最初の管理者、ワークスペース、Docker とデスクトップのビルド | 完了 |
| M1 執筆 | 作品ライブラリ、エディタ、下書きと版、素材、エクスポート | 完了 |
| M2 AI と資料 | モデル設定、構成案と初稿、書き換え、提案、資料 | 完了 |
| M3 プラットフォーム別原稿 | プラットフォーム仕様、別原稿、カバー画像の切り抜き、プラットフォーム別プレビューと書き出し | 次の段階 |
| M4 アカウントと投稿 | メンバー、アカウント、環境、プロキシ、実行ノード、画面の引き継ぎ、スナップショット、ジョブ、予約投稿 | 計画中 |
| M5 振り返りと 1.0 | 統計、受領情報、旧データのインポート、診断情報の書き出し、1.0 リリース | 計画中 |

各段階の受け入れ基準は[製品ブループリント](docs/product-blueprint.md#5-分期与验收)を参照してください。

## 利用とライセンス

ThingPrism は [Apache License 2.0](LICENSE) で公開されています。ライセンスの条件に従い、商用を含めて利用・改変・再配布できます。

ThingPrism は、ご自身が所有するアカウント、または運用を許可されたアカウントでのみ使用し、各プラットフォームの利用規約を守ってください。ThingPrism にはフィンガープリントの偽装、検出回避、CAPTCHA の突破、プラットフォームのスクレイピングといった機能は含まれず、これらを追加する貢献も受け付けません。ログインと認証は常に人が行います。

## Star 推移

<a href="https://star-history.com/#mqttsnet/thingprism&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=mqttsnet/thingprism&type=Date&theme=dark" />
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=mqttsnet/thingprism&type=Date" />
    <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=mqttsnet/thingprism&type=Date" />
  </picture>
</a>

## コントリビューター

<a href="https://github.com/mqttsnet/thingprism/graphs/contributors">
  <img src="https://contrib.rocks/image?repo=mqttsnet/thingprism&max=100&columns=12" alt="Contributors" />
</a>

コントリビューションを歓迎します。プルリクエストを送る前に[コントリビューターガイド](CONTRIBUTING.md)をお読みください。

## お問い合わせ

- 不具合の報告・機能の要望：[GitHub Issues](https://github.com/mqttsnet/thingprism/issues)
- プルリクエスト：[GitHub Pull Requests](https://github.com/mqttsnet/thingprism/pulls)
- ビジネスに関するお問い合わせ：[mqttsnet@163.com](mailto:mqttsnet@163.com)

不具合の報告と機能の要望は、GitHub Issues のみで受け付けています。

## 関連プロジェクト

- [thinglinks](https://github.com/mqttsnet/thinglinks)：MqttsNet コミュニティによるマルチテナント型クラウド IoT プラットフォーム

---

<div align="center">

Copyright &copy; 2026-present [MqttsNet](https://mqttsnet.com). [Apache License 2.0](LICENSE) で公開されています。

</div>
