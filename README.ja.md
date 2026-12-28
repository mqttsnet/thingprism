<div align="center">

<a href="https://github.com/mqttsnet/thingprism">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img src="docs/images/logo.svg" alt="ThingPrism" width="360">
  </picture>
</a>

# ThingPrism

**すべての AI アカウントを一か所で管理：残り枠の一覧、アカウントプール、アカウントごとのプロキシ、複数ウィンドウの同時利用、ほかのアプリ向けのゲートウェイ**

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
[![Docs](https://img.shields.io/badge/Docs-Architecture-2EA44F?style=for-the-badge)](docs/architecture.md)

</div>

---

> [!NOTE]
> 0.1 から、ThingPrism は AI アカウントのハブです。0.0.x のコンテンツ配信プラットフォームを置き換えます。アップグレードするとユーザーとワークスペースは残り、以前のコンテンツは削除されます。[0.0.x からのアップグレード](#00x-からのアップグレード)を参照してください。

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/overview-dark.png">
  <img src="docs/images/overview-light.png" alt="概要画面：どのツールがどのアカウントを使っているか、各クォータの残量が一目で分かります。画像はデモデータです。">
</picture>

<sub>概要画面：どのツールがどのアカウントを使っているか、各クォータの残量が一目で分かります。画像はデモデータです。</sub>

## 概要

プリズムは一筋の光を多くの色に分けます。ThingPrism は多くの AI アカウントへの一つの入口です。OpenAI と Claude のサブスクリプション、および各社や互換 API の API キーに対応します。

アカウントの追加は一度だけ。残りの利用枠を確認し、プールに適切なアカウントを選ばせ、アカウントごとに専用のプロキシと領域を割り当て、切り替え後も同じ会話を続けられます。データは自分のコンピューターに残り、チームでは一台のサーバーを共有できます。

アカウントの使い方は三つです。

| | 作業 | チャット | ゲートウェイ |
|---|---|---|---|
| 用途 | コンピューター上の作業を AI に任せる：コード、文書、ファイル | 提供元のサイトと同じように質問や会話をする | ほかのアプリで AI を使う |
| 方法 | 提供元のコマンドラインを起動。Codex はデスクトップアプリも可 | 提供元の公式サイトを、アカウントごとに分けた領域で開く | 一つのアドレスと一つのキー。OpenAI と Anthropic のプロトコルに対応 |
| 対応 | Codex、Claude Code、Kimi Code、Grok Build、OpenCode、GitHub Copilot、Antigravity | ChatGPT、Claude、Gemini、Copilot、Grok、Perplexity、Doubao、Qwen、Kimi、DeepSeek など | OpenAI、Claude、Google、Grok、DeepSeek、Qwen、Kimi、Zhipu、Doubao、MiniMax、Mistral、OpenRouter、Ollama とその他の互換 API の API キー |

サインインは常に公式のプログラムと公式サイトで行います。ThingPrism はサインイン情報をコンピューター間でコピーせず（自分のサインインを自分の別のコンピューターへ移すことはできます）、会話の内容も記録しません。

**デスクトップ版か Docker か。** 公式ツールと公式サイトには画面のあるコンピューターが必要です。自分のアカウントを管理する場合は[デスクトップ版](#デスクトップアプリmacoswindowslinux)をインストールしてください。Docker イメージはサーバーです。ゲートウェイ、API キー、チームと、[接続したコンピューター](#自分のコンピューターを接続する)を受け持ち、公式ツールは含みません。

## システム構成

```mermaid
flowchart LR
  subgraph C["クライアント"]
    WEB["Web UI<br/>Vue 3"]
    DESK["デスクトップアプリ<br/>macOS · Windows · Linux"]
  end
  APPS(["ほかのアプリ"])
  subgraph Server["ThingPrism サーバー · Python"]
    API["api<br/>アカウント、プール、プロキシ"]
    WORKER["worker<br/>利用枠とジョブ"]
    RUNNER["runner<br/>公式ツールを起動"]
    GW["ゲートウェイ<br/>OpenAI / Anthropic プロトコル"]
  end
  DB[("SQLite / PostgreSQL")]
  WEB --> API
  DESK --> API
  API --> DB
  WORKER --> DB
  RUNNER --> API
  RUNNER --> TOOLS(["公式ツール"])
  TOOLS -- アカウントごとのプロキシ --> AI(["AI 提供元"])
  APPS --> GW
  GW -- API キー --> AI
```

すべてのロールをひとつのイメージで実行します。既定の `thingprism all` は、API と Web UI の提供と、動作しているコンピューターでの処理をひとつのプロセスで行い、個人モード・チームモード・デスクトップアプリのいずれもこれで起動します。詳しくは[アーキテクチャ](docs/architecture.md)（中国語）を参照してください。

## 主な機能

| 機能 | 説明 |
|------|------|
| **アカウント** | 提供元ごとに整理し、利用枠、リセット時刻、プラン、タグ、状態を一覧で表示。提供元が対応する方法でサインイン：ブラウザー、リンクのコピー、デバイスコード、API キー、このコンピューターの既存のサインイン |
| **プール** | 自分の複数のアカウントをまとめて使用。四つの選択方法、枠が尽きる前の切り替え、エラー後の待機、選択理由の表示 |
| **作業** | 同じツールを複数のウィンドウで開き、それぞれ別のアカウントを使用。新規、既存のコピー、元の環境から選択。切り替え後も同じ会話を継続。ThingPrism 自身のターミナルで動かし、別のコンピューターのウィンドウもページから操作可能 |
| **プロキシ** | アカウントごとに一つの出口。国、遅延の履歴、IP の品質を表示。接続できない場合や国が変わった場合はアカウントを一時停止し、直接接続には切り替えません |
| **チャット** | 提供元の公式サイトをアカウントごとに別々のサインインで表示。デスクトップ版の中、または Chrome や Edge の専用ウィンドウで開きます |
| **専用の領域** | アカウントごとに専用のディレクトリ、ブラウザーデータ、設定。タイムゾーンと言語はプロキシに合わせ、変更も可能。サイトから何が見えるかも確認できます |
| **コンピューター** | 自分のコンピューターをサーバーに接続し、そこにあるアカウントを使用。別のコンピューターへは、パスワードで保護したファイルでアカウントを移せます |
| **ゲートウェイ** | ほかのアプリ向けの一つのアドレスとキー。OpenAI と Anthropic のプロトコルに対応し、代替順とアプリごとのトークン上限を設定。使用するのは API キーで、サブスクリプションのサインインではありません |
| **スキルと MCP** | Codex、Claude Code などで共通の一覧。どのツールで使うかを項目ごとに選択 |
| **使用量** | アカウント、プロジェクト、モデル別のトークン数。入力、キャッシュ、出力、推論を分けて集計 |
| **ログ** | 一つの操作を一件で記録：各手順、失敗した箇所、理由、解決ボタン。キー、パスワード、会話は記録しません |
| **バックアップ** | 毎日の自動バックアップ、ページからの復元（PostgreSQL ではコマンド）、パスワードで保護したダウンロード。サブスクリプションのサインイン情報は含みません |
| **チーム** | 一台のサーバーを複数人で共有：所有者、管理者、メンバー、閲覧者の役割、招待、プールとプロキシの共有、会社が購入した席の割り当て、月ごとの上限。会話とメンバー個人のアカウントは見えません |
| **言語** | 英語と簡体字中国語 |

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

ThingPrism を動かすだけなら Docker だけで十分です。それ以外は開発用です。

### 個人モード（Docker + SQLite）

いちばん手軽なのは Docker Hub のビルド済みイメージ [`mqttsnet/thingprism`](https://hub.docker.com/r/mqttsnet/thingprism)（linux/amd64・linux/arm64）を使う方法です：

```bash
docker run -d --name thingprism --restart unless-stopped -p 127.0.0.1:8736:8736 -v thingprism-data:/data mqttsnet/thingprism:latest
docker exec thingprism cat /data/setup-token
```

<http://127.0.0.1:8736> を開き、セットアップトークンを使って最初の管理者を作成します。データベース、ブラウザプロファイル、サービス鍵は `thingprism-data` ボリュームに保存されます。

Compose を使う場合（このリポジトリをクローンして）：

```bash
git clone https://github.com/mqttsnet/thingprism.git
cd thingprism
docker compose -f deploy/compose/compose.yaml up -d
docker compose -f deploy/compose/compose.yaml exec thingprism cat /data/setup-token
```

自分でビルドしたイメージを使う場合は `make image && make up` を実行します。

### チームモード（Docker + PostgreSQL）

```bash
export THINGPRISM_DB_PASSWORD='choose-a-strong-password'
docker compose -f deploy/compose/compose.team.yaml up -d
```

自分でビルドしたイメージを使う場合は `THINGPRISM_IMAGE=thingprism:local` を設定します。サービスは既定で `127.0.0.1:8736` のみで待ち受けます。他のマシンから利用する場合は、HTTPS リバースプロキシを前段に置き、`THINGPRISM_BIND=0.0.0.0` と `THINGPRISM_COOKIE_SECURE=true` を設定してください。

API Key とプロキシのパスワードはサービス鍵で暗号化して保存されます。`THINGPRISM_SECRET_KEY`（16 文字以上）も `THINGPRISM_SECRET_KEY_FILE` も設定しない場合は `/data/secret-key` に生成されるので、データボリュームと一緒にバックアップしてください。鍵が変わると、管理者が API Key を入力し直す必要があります。

任意：Google または GitHub でログインできます。Google Cloud コンソールで種類「ウェブ アプリケーション」の OAuth クライアントを、または GitHub で OAuth App を作成し、コールバック URL に `https://<ホスト名>/api/auth/oauth/google/callback`（GitHub は `…/github/callback`）を登録します。そのうえで `THINGPRISM_PUBLIC_URL=https://<ホスト名>` と、`THINGPRISM_GOOGLE_CLIENT_ID` と `THINGPRISM_GOOGLE_CLIENT_SECRET`、または `THINGPRISM_GITHUB_CLIENT_ID` と `THINGPRISM_GITHUB_CLIENT_SECRET` を設定します（GitHub Enterprise Server では `THINGPRISM_GITHUB_URL` も）。これらのアカウントからユーザーが自動作成されることはありません。確認済みメールアドレスが既存ユーザーと一致すれば初回ログイン時に連携され、それ以外はパスワードでログインしてから右上の「我的账户 → 第三方登录」（その他のログイン方法）で連携します。

任意：新規登録を開放できます。最初の管理者がスーパー管理者です。初回セットアップ時、その後は「设置 → 管理 → 注册与登录」で、誰が登録できるかを選びます：開放しない（アカウントは管理者が作成し、メンバーはワークスペースが招待）、登録リンクを持つ人のみ、または誰でも（管理者の承認を必須にできます）。プラットフォーム管理者は「注册链接」で人数と有効期限を限定した登録リンクを発行し、「用户」でユーザーの承認・停止・パスワードリセットを行い、「工作区」で各ワークスペースの機能とメンバー数・アカウント数の上限を決めます。管理者に見えるのはワークスペースの所有者と規模だけで、内容は見えません。メール認証コードでアドレスを確認するには、`THINGPRISM_SMTP_HOST`、`THINGPRISM_SMTP_PORT`（既定 587）、`THINGPRISM_SMTP_SECURITY`（既定 `starttls`、ほかに `ssl` または `none`）、`THINGPRISM_SMTP_USERNAME`、`THINGPRISM_SMTP_PASSWORD`、`THINGPRISM_MAIL_FROM` で送信メールを設定します。この送信設定は登録コード、承認通知、テストメール専用です。招待と通知は、各ワークスペースが「设置 → 管理 → 发信邮箱」で設定したメールサーバーから送られます。唯一のスーパー管理者がログインできなくなったときは `docker compose exec thingprism thingprism users reset-password <メール> --stdin` または `users set-role <メール> superadmin` を実行します。

### 自分のコンピューターを接続する

OpenAI と Claude のアカウントは、コンテナーではなく各自のコンピューターに置きます。

1. サーバーで「设置 → 电脑 → 连接电脑」（設定 → コンピューター → 接続）を開き、リンクをコピーします。リンクは一回限り、10 分間有効です。
2. 自分のコンピューターに[デスクトップ版](#デスクトップアプリmacoswindowslinux)をインストールし、「设置 → 电脑 → 连接到服务器」（設定 → コンピューター → サーバーに接続）に貼り付けます。

コンピューターは接続した本人のものです。サインイン情報はその中に残り、デスクトップ版の自分のアカウントとは別に保存されます。接続はコンピューター側から行うため、ルーターの設定は不要です。自分のネットワークの外にあるサーバーには HTTPS が必要です。どちらの側からでも、いつでも切断できます。

### 0.0.x からのアップグレード

0.0.x は別の製品（コンテンツの作成と公開）でした。アップグレード後も、ユーザー、ワークスペース、メンバー、招待、メールサーバーの設定は残ります。作品、素材、プラットフォームのアカウント、公開記録、モデル設定は、データベースを自動でバックアップしたうえで削除されます（PostgreSQL は事前に自分でバックアップしてください）。以前の製品を使い続ける場合はイメージを `mqttsnet/thingprism:0.0.9` に固定してください。アップグレード後でも、そのバックアップで 0.0.9 に戻せます。手順は[リリースと保守](docs/release-maintenance.md)を参照してください。

### アップグレード

```bash
docker compose -f deploy/compose/compose.yaml pull
docker compose -f deploy/compose/compose.yaml up -d
```

新しいバージョンの起動時にマイグレーションが実行されます。SQLite では先にデータベースを `/data/backups/` へバックアップします。0.0.x からの PostgreSQL も同様です。PostgreSQL の以降のアップグレードでは、事前に `pg_dump` または `thingprism backup`（下記）でバックアップしてください。マイグレーションはすべて完了するか、何も変更しないかのどちらかです。途中で失敗したり電源が切れたりしてもデータベースは元のままで、理由と対処がログに出ます。`docker run` で動かしている場合は、イメージを取得して同じボリュームでコンテナを作り直します。ダウングレードはサポートしていません。新しいバージョンや別ブランチのビルドがマイグレーションしたデータベースでは、サーバーは起動せず、どのビルドがマイグレーションしたかと最新のバックアップの場所をログに出して終了します。各リリースの前に、公開したすべてのイメージからのアップグレードを SQLite と PostgreSQL で検証しています。詳しくは[リリースと保守](docs/release-maintenance.md)を参照してください。

**バックアップと復元**：`docker compose exec -T thingprism thingprism backup -o - > thingprism-backup.tar.gz` で、サーバーを止めずにデータベースと自動生成されたサービスキーを 1 つのファイルに書き出します（SQLite と PostgreSQL のどちらでも使え、互いに復元できます）。データのないインストールに復元するには、`docker compose stop thingprism` のあと `docker compose run --rm -T thingprism thingprism restore - < thingprism-backup.tar.gz` を実行し、`docker compose up -d` で起動します。サブスクリプションのログインは含まれません。各コンピューターにしかないため、別の PC に移したら一度ログインし直してください。このファイルで保存済みのキーやパスワードを開けるため、大切に保管してください。詳しくは[リリースと保守](docs/release-maintenance.md)の「备份与恢复」を参照してください。

### デスクトップアプリ（macOS・Windows・Linux）

[最新のリリース](https://github.com/mqttsnet/thingprism/releases/latest)からお使いのシステム向けのインストーラーをダウンロードしてください。macOS は `.dmg`（Apple シリコンまたは Intel）、Windows x64 は `-setup.exe` または `.msi`、Linux x64 と arm64 は `.deb`・`.rpm`・`.AppImage` です。ダウンロードしたファイルはリリースの `SHA256SUMS.txt` で検証できます。インストーラーにはまだコード署名がないため、初回はシステムに一度止められます。

- **macOS**：ThingPrism を「アプリケーション」にドラッグして開きます。検証できないというメッセージが出たら「完了」を選び、「システム設定 → プライバシーとセキュリティ」を下にスクロールして ThingPrism の横の「このまま開く」を選び、もう一度メッセージが出たら「開く」を選んでください。必要なのは最初の一度だけです。ターミナルで `xattr -dr com.apple.quarantine /Applications/ThingPrism.app` を一度実行しても構いません。初回の起動は macOS がアプリを検査するため、最大 1 分ほどかかることがあります。
- **Windows**：SmartScreen の警告で「詳細情報 → 実行」を選んでください。
- **Linux**：`.AppImage` には FUSE 2（Ubuntu 24.04 は `libfuse2t64`、Ubuntu 22.04 と Debian は `libfuse2`、Fedora は `fuse-libs`）と実行権限（`chmod +x`）が必要です。`.deb` と `.rpm` は必要なものを一緒にインストールします。

インストーラーを自分でビルドする場合：

```bash
pnpm install
pnpm --filter @thingprism/desktop build
```

ビルドではサーバーと Web UI をサイドカーにまとめ、`apps/desktop/src-tauri/target/release/bundle/` に各プラットフォーム向けのインストーラーを生成します。Rust ツールチェーンがない環境では、`make desktop-linux` で Docker を使って Linux パッケージをビルドできます。詳しくは [apps/desktop](apps/desktop/README.md) を参照してください。

### 開発

```bash
make dev       # API のホットリロード + Vite（http://127.0.0.1:5173、セットアップトークン：thingprism-dev）
make check     # フォーマット、lint、型、ユニットテスト、OpenAPI 契約、バージョン整合性
make test-pg   # PostgreSQL でバックエンドテストを実行
make image && make smoke && make upgrade-release && make e2e   # イメージのスモークテスト、公開済みイメージからのアップグレード、SQLite と PostgreSQL でのブラウザテスト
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
│       ├── runner/         # PC 上の作業：アカウント領域、サインイン、公式ツールの起動
│       ├── integrations/   # AI 提供元（1 社 1 フォルダー）、プロキシ、モデルのプロトコル、ツール設定、メール
│       └── migrations/     # Alembic（前進のみ）
├── contracts/              # サーバーから生成した OpenAPI ドキュメント
├── e2e/                    # Docker イメージに対する Playwright ブラウザテスト
├── deploy/
│   ├── docker/             # 実行イメージ
│   └── compose/            # 個人・チーム・開発用の構成
├── docs/                   # アーキテクチャとリリースの文書（中国語）
└── scripts/                # バージョン同期、スモークテスト、アップグレードのリハーサル、リリース
```

## ドキュメント

| ドキュメント | 内容 |
|--------------|------|
| [アーキテクチャ](docs/architecture.md) | 実行形態、モジュール、アカウントとプロキシの境界、セキュリティ、技術スタック、ローカル検証 |
| [リリースと保守](docs/release-maintenance.md) | イメージとデスクトップ版のリリース、アップグレード、バックアップ、復旧 |

ドキュメントは中国語で書かれています。コントリビューター向けの規約は [AGENTS.md](AGENTS.md) と [CONTRIBUTING.md](CONTRIBUTING.md) にあります。

## ロードマップ

| バージョン | 範囲 | 状態 |
|------------|------|------|
| 0.1 | アカウント、プール、プロキシ、作業、チャット、ゲートウェイ、スキルと MCP、使用量、ログ、チーム、コンピューターの接続。macOS・Windows・Linux のデスクトップ版と Docker | 現行版 |
| 以降 | 対応する公式ツールの追加、画面のないコンピューターの接続、スマートフォンからの操作 | 開発中 |

## 利用とライセンス

ThingPrism は [Apache License 2.0](LICENSE) で公開されています。ライセンスの条件に従い、商用を含めて利用・改変・再配布できます。

自分が所有する、または使用を許可されたアカウントだけで利用し、各提供元の規約を守ってください。ThingPrism にはフィンガープリントの偽装、検知回避、CAPTCHA の突破、スクレイピングの機能はなく、サブスクリプションの転売や共有も行いません。これらを追加するコントリビューションは受け付けません。製品名とロゴは各所有者に帰属し、ThingPrism はそれらと提携関係にありません。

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
