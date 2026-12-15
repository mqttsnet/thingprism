<div align="center">

<a href="https://github.com/mqttsnet/thingprism">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
    <img src="docs/images/logo.svg" alt="ThingPrism" width="360">
  </picture>
</a>

# ThingPrism

**セルフホスト型 AI 運用自動化プラットフォーム：AI タスクと MCP · アカウント分離 · コンテンツ制作と配信 · ユーザー・ワークスペース・権限**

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
> ThingPrism 0.0.9 はプレビュー版です。M0〜M5 は 1.0 リリースを除いて完了しています。小紅書（RED）・抖音（Douyin）・快手（Kuaishou）・閑魚（Xianyu）への投稿は模擬プラットフォームのページで検証済みですが、実際のプラットフォームアカウントではまだ検証していません。Instagram・Facebook・Threads・X・LinkedIn・TikTok・YouTube・Pinterest・Bluesky は公式 API で投稿し、模擬 API でのみ検証しています（実際のプラットフォームでは未検証）。バックアップを取り、本番データにはまだ使用しないでください。

## 概要

ThingPrism は、チームが各プラットフォームで繰り返し行う運用作業を AI タスクと自動化に任せ、人は許可・確認・引き継ぎを担う、セルフホスト型のプラットフォームです。ユーザーと登録、ワークスペース（チームごとにデータを分離）、ロールと権限、独立した環境を持つプラットフォームアカウント、AI タスクと MCP はすべてのモジュールの共通基盤で、各ワークスペースで使えるモジュールはプラットフォーム管理者が決めます。最初のモジュールはコンテンツ制作と配信で、複数のプラットフォームで画像付きの記事を発信する個人やチームを対象にしています。

**対応プラットフォーム**（各プラットフォームの Web 版から投稿）：

![Xiaohongshu](https://img.shields.io/badge/%E5%B0%8F%E7%BA%A2%E4%B9%A6-FF2442?style=for-the-badge&logo=xiaohongshu&logoColor=white) ![Douyin](https://img.shields.io/badge/%E6%8A%96%E9%9F%B3-000000?style=for-the-badge&logo=tiktok&logoColor=white) ![Kuaishou](https://img.shields.io/badge/%E5%BF%AB%E6%89%8B-FF4906?style=for-the-badge&logo=kuaishou&logoColor=white) ![Xianyu](https://img.shields.io/badge/%E9%97%B2%E9%B1%BC-FFE60F?style=for-the-badge)

**海外プラットフォーム**（各プラットフォームの公式 API から投稿、ブラウザー不要）：

![Instagram](https://img.shields.io/badge/Instagram-E4405F?style=for-the-badge&logo=instagram&logoColor=white) ![Facebook](https://img.shields.io/badge/Facebook-0866FF?style=for-the-badge&logo=facebook&logoColor=white) ![Threads](https://img.shields.io/badge/Threads-000000?style=for-the-badge&logo=threads&logoColor=white) ![X](https://img.shields.io/badge/X-000000?style=for-the-badge&logo=x&logoColor=white) ![LinkedIn](https://img.shields.io/badge/LinkedIn-0A66C2?style=for-the-badge&logo=linkedin&logoColor=white) ![TikTok](https://img.shields.io/badge/TikTok-000000?style=for-the-badge&logo=tiktok&logoColor=white) ![YouTube](https://img.shields.io/badge/YouTube-FF0000?style=for-the-badge&logo=youtube&logoColor=white) ![Pinterest](https://img.shields.io/badge/Pinterest-BD081C?style=for-the-badge&logo=pinterest&logoColor=white) ![Bluesky](https://img.shields.io/badge/Bluesky-0285FF?style=for-the-badge&logo=bluesky&logoColor=white)

コンテンツはひとつひとつが**作品**です。作品を執筆・修正すると、保存した版はすべて残ります。ひとつの原稿から、プラットフォームごとに**プラットフォーム別原稿**を派生させ、そのプラットフォームの項目と制限でチェックします。プラットフォーム別原稿は**プラットフォームアカウント**から投稿します。Web 版から投稿するプラットフォームでは、各アカウントが専用のブラウザ環境とプロキシを持ち、**実行ノード**（サーバー自身または別の PC）で動作します。海外プラットフォームのアカウントは一度認可すれば、サーバーが公式 API で投稿します。ログインと認証は常に人が行い、同じ内容が二重に投稿されることはありません。

執筆にはプラットフォームのアカウントも AI モデルもインターネット接続も必要ありません。ThingPrism は、個人なら SQLite、チームなら PostgreSQL と組み合わせた単一の Docker コンテナとして、または macOS・Windows・Linux のデスクトップアプリとして動作します。

## スクリーンショット

Docker イメージと架空のデータで撮影しています（`make screenshots`）。

<p align="center"><img src="docs/images/screenshots/workbench.png" alt="ワークベンチ" width="100%"><br><sub>ワークベンチ：対応が必要なこと、主要な数字、次の投稿</sub></p>

<table>
  <tr>
    <td width="50%"><img src="docs/images/screenshots/editor.png" alt="エディター" width="100%"><br><sub>マスター原稿の執筆</sub></td>
    <td width="50%"><img src="docs/images/screenshots/variant.png" alt="プラットフォーム原稿" width="100%"><br><sub>小紅書向け原稿：投稿前チェックとスマホプレビュー</sub></td>
  </tr>
  <tr>
    <td width="50%"><img src="docs/images/screenshots/accounts.png" alt="アカウント" width="100%"><br><sub>プラットフォームアカウント</sub></td>
    <td width="50%"><img src="docs/images/screenshots/calendar.png" alt="カレンダー" width="100%"><br><sub>投稿カレンダー</sub></td>
  </tr>
</table>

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
  WORKER -- 公式 API --> OVERSEAS(["海外プラットフォーム"])
```

すべてのロールをひとつのイメージで実行します。既定の `thingprism all` は、API と Web UI の提供、予約の処理、組み込みの実行ノードをひとつのプロセスで動かし、個人モード・チームモード・デスクトップアプリのいずれもこれで起動します。`thingprism runner` は別の PC で実行ノードを動かします。実行ノードはサーバーへ外向きに接続するため、NAT の内側にも置けます。詳しくは[アーキテクチャ](docs/architecture.md)（中国語）を参照してください。

## 主な機能

| 機能 | 説明 |
|------|------|
| **作品と版管理** | 画像付きリッチテキストエディタ。編集中の下書きは複数ウィンドウでの競合を検出し、保存した版は変更されず、履歴から復元できます |
| **素材とエクスポート** | コンテンツアドレス方式の画像ライブラリ。参照中の素材は削除されません。オフライン HTML・Markdown・プレーンテキストへの書き出し |
| **AI 支援** | OpenAI 互換の任意のモデルで、構成案や初稿の作成、選択範囲の書き換え。出力はまず提案となり、承認するまで原稿は変わりません |
| **AI タスク** | やりたいことを一文で伝えると、AI が ThingPrism の機能で進めます：確認、執筆、プラットフォーム版の作成、ログイン確認、投稿の予約。各ステップが見え、投稿は必ず承認を待ち、原稿の変更は提案として届きます。毎日・毎週の定期実行とテンプレートがあります |
| **MCP サーバー** | Claude Code、Claude Desktop、Cursor などの MCP クライアントが個人アクセストークンで同じツールを使えます。権限は読み取り・変更・投稿から選べ、本人のロールを超えず、いつでも取り消せます |
| **海外プラットフォーム** | Instagram、Facebook ページ、Threads、X、LinkedIn、TikTok、YouTube、Pinterest、Bluesky に公式 API で投稿します。管理者が各プラットフォームの開発者アプリを一度登録し、メンバーはプラットフォームのページでアカウントを認可します（Bluesky はアプリパスワード）。投稿はサーバーが直接行い、ブラウザー・実行ノード・プロキシは不要です。トークンは暗号化して保存し、自動で更新します |
| **資料** | Web ページ、メモ、文書（PDF・DOCX・Markdown）を作品とともに保存し、AI のコンテキストとして利用。SearXNG または Brave によるウェブ検索も可能 |
| **プラットフォーム別原稿** | 原稿からプラットフォームごとの原稿を派生し、項目・文字数制限の表示とカバー画像の切り抜きに対応。原稿が更新されると差分を提示し、手動の修正を上書きしません |
| **アカウントと環境** | アカウントごとに独立したブラウザプロファイルとプロキシ。同じアカウントの操作は同時にひとつだけ。リモート画面でログインや引き継ぎができ、Cookie は見えません。予約投稿の前にログイン状態を自動チェックし、アカウント詳細にはタイムラインがあります |
| **アカウントの一括管理** | プラットフォーム・状態・タグ・担当者で絞り込み。複数アカウントの一括変更、一時停止、ログインチェック。表からの貼り付けや CSV ファイルでアカウントを一括追加し、一覧を表計算用に書き出し。プロキシを一括で貼り付けて出口 IP を確認 |
| **実行ノード** | 組み込みの実行ノードに加え、ワンタイムトークンで他の PC を追加できます。各ノードは自分のアカウントのブラウザプロファイルを保持します |
| **安全な投稿** | 投稿スナップショットの固定と冪等なリクエスト、予約カレンダー。結果が不明なジョブは自動で再試行せず、人の確認を待ちます |
| **チーム** | ワークスペースと 5 つのロール（オーナー、管理者、運用、編集、閲覧）。招待リンク、アカウント単位の権限付与、操作ログ |
| **メール** | 管理者が任意の SMTP メールボックスを設定（QQ メール、163、Tencent Exmail、Alibaba Cloud、Gmail、Outlook のプリセットあり）。招待をメールで送り、投稿の失敗や未確認、ログインが必要なアカウント、オフラインの実行ノード、新しいメンバーを短いまとめメールで知らせます。受け取る内容は各自で選べます |
| **振り返り** | 作品・アカウントごとの結果、失敗理由と対処のアドバイス。未接続のプラットフォーム指標は推定せず「未接続」と表示 |
| **保守** | 匿名化した診断パッケージ、バックアップと復元（`thingprism backup` / `restore`）、マイグレーション前の SQLite 自動バックアップ、アップグレードのリハーサル、旧アプリからの読み取り専用インポート |
| **デプロイ** | linux/amd64・linux/arm64 の Docker イメージ（SQLite または PostgreSQL）と、macOS・Windows・Linux 向けデスクトップアプリ |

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

<http://127.0.0.1:8736> を開き、セットアップトークンを使って最初の管理者を作成します。データベース、素材、ブラウザプロファイル、サービス鍵は `thingprism-data` ボリュームに保存されます。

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

モデルと検索サービスの API Key はサービス鍵で暗号化して保存されます。`THINGPRISM_SECRET_KEY`（16 文字以上）も `THINGPRISM_SECRET_KEY_FILE` も設定しない場合は `/data/secret-key` に生成されるので、データボリュームと一緒にバックアップしてください。鍵が変わると、管理者が API Key を入力し直す必要があります。

任意：Google または GitHub でログインできます。Google Cloud コンソールで種類「ウェブ アプリケーション」の OAuth クライアントを、または GitHub で OAuth App を作成し、コールバック URL に `https://<ホスト名>/api/auth/oauth/google/callback`（GitHub は `…/github/callback`）を登録します。そのうえで `THINGPRISM_PUBLIC_URL=https://<ホスト名>` と、`THINGPRISM_GOOGLE_CLIENT_ID` と `THINGPRISM_GOOGLE_CLIENT_SECRET`、または `THINGPRISM_GITHUB_CLIENT_ID` と `THINGPRISM_GITHUB_CLIENT_SECRET` を設定します（GitHub Enterprise Server では `THINGPRISM_GITHUB_URL` も）。これらのアカウントからユーザーが自動作成されることはありません。確認済みメールアドレスが既存ユーザーと一致すれば初回ログイン時に連携され、それ以外はパスワードでログインしてから「设置 → 登录方式」で連携します。

任意：新規登録を開放できます。最初の管理者がスーパー管理者です。初回セットアップ時、その後は「设置 → 平台管理 → 注册与登录」で、誰が登録できるかを選びます：開放しない（アカウントは管理者が作成し、メンバーはワークスペースが招待）、登録リンクを持つ人のみ、または誰でも（管理者の承認を必須にできます）。プラットフォーム管理者は「注册链接」で人数と有効期限を限定した登録リンクを発行し、「用户」でユーザーの承認・停止・パスワードリセットを行い、「工作区与功能」で各ワークスペースのモジュールとメンバー数・アカウント数の上限を決めます。管理者に見えるのはワークスペースの所有者と規模だけで、内容は見えません。メール認証コードでアドレスを確認するには、`THINGPRISM_SMTP_HOST`、`THINGPRISM_SMTP_PORT`（既定 587）、`THINGPRISM_SMTP_SECURITY`（既定 `starttls`、ほかに `ssl` または `none`）、`THINGPRISM_SMTP_USERNAME`、`THINGPRISM_SMTP_PASSWORD`、`THINGPRISM_MAIL_FROM` で送信メールを設定します。この送信設定は登録コード、承認通知、テストメール専用です。招待と通知は、各ワークスペースが「设置 → 邮件服务」で設定したメールサーバーから送られます。唯一のスーパー管理者がログインできなくなったときは `docker compose exec thingprism thingprism users reset-password <メール> --stdin` または `users set-role <メール> superadmin` を実行します。

### 別の PC で実行ノードを動かす

アカウントは既定でサーバー組み込みの実行ノードを使います。一部のアカウントのブラウザを別の PC に置くには、「执行节点」（実行ノード）ページでノードを追加します。ワンタイムトークンと起動コマンドが表示されます：

```bash
docker run -d --name thingprism-runner --restart unless-stopped -v thingprism-runner:/data mqttsnet/thingprism:latest thingprism runner --server https://thingprism.example.com --token tpr_...
```

実行ノードはサーバーへ外向きに接続するため、NAT の内側にも置けます。実行ノードはサーバーと同時にアップグレードしてください。両者は同じプロトコルバージョンしか受け付けません。

### アップグレード

```bash
docker compose -f deploy/compose/compose.yaml pull
docker compose -f deploy/compose/compose.yaml up -d
```

新しいバージョンの起動時にマイグレーションが実行されます。SQLite では先にデータベースを `/data/backups/` へバックアップします。素材ファイルやブラウザ環境も含めてバックアップする場合や PostgreSQL の場合は、アップグレード前に `thingprism backup` を実行してください（下記）。`docker run` で動かしている場合は、イメージを取得して同じボリュームでコンテナを作り直します。ダウングレードはサポートしていません。新しいバージョンや別ブランチのビルドがマイグレーションしたデータベースでは、サーバーは起動せず、どのビルドがマイグレーションしたかと最新のバックアップの場所をログに出して終了します。各リリースの前に、直前のリリース（SQLite と PostgreSQL）と、それ以前に公開したすべてのイメージからのアップグレードを検証しています。詳しくは[リリースと保守](docs/release-maintenance.md)を参照してください。

**バックアップと復元**：`docker compose exec -T thingprism thingprism backup -o - > thingprism-backup.tar.gz` で、サーバーを止めずにデータベース、素材ファイル、このマシンのブラウザ環境、自動生成されたサービスキーを 1 つのファイルに書き出します（SQLite と PostgreSQL のどちらでも使え、互いに復元できます）。データのないインストールに復元するには、`docker compose stop thingprism` のあと `docker compose run --rm -T thingprism thingprism restore - < thingprism-backup.tar.gz` を実行し、`docker compose up -d` で起動します。このファイルで保存済みのパスワードやログイン状態を開けるため、大切に保管してください。詳しくは[リリースと保守](docs/release-maintenance.md)の「备份与恢复」を参照してください。

### デスクトップアプリ（macOS・Windows・Linux）

[最新のリリース](https://github.com/mqttsnet/thingprism/releases/latest)からお使いのシステム向けのインストーラーをダウンロードしてください。macOS は `.dmg`（Apple シリコンまたは Intel）、Windows x64 は `-setup.exe` または `.msi`、Linux x64 と arm64 は `.deb`・`.rpm`・`.AppImage` です。ダウンロードしたファイルはリリースの `SHA256SUMS.txt` で検証できます。インストーラーにはまだコード署名がないため、初回はシステムに一度止められます。

- **macOS**：ThingPrism を「アプリケーション」にドラッグして開きます。検証できないというメッセージが出たら「完了」を選び、「システム設定 → プライバシーとセキュリティ」で ThingPrism の横の「このまま開く」を選んでください。ターミナルで `xattr -dr com.apple.quarantine /Applications/ThingPrism.app` を一度実行しても構いません。初回の起動は macOS がアプリを検査するため、最大 1 分ほどかかることがあります。
- **Windows**：SmartScreen の警告で「詳細情報 → 実行」を選んでください。
- **Linux**：`.AppImage` には FUSE 2（Ubuntu 24.04 は `libfuse2t64`、Ubuntu 22.04 と Debian は `libfuse2`、Fedora は `fuse-libs`）と実行権限（`chmod +x`）が必要です。`.deb` と `.rpm` は必要なものを一緒にインストールします。

インストーラーを自分でビルドする場合：

```bash
pnpm install
pnpm --filter @thingprism/desktop build
```

ビルドではサーバーと Web UI をサイドカーにまとめ、`apps/desktop/src-tauri/target/release/bundle/` に各プラットフォーム向けのインストーラーを生成します。Rust ツールチェーンがない環境では、`make desktop-linux` で Docker を使って Linux パッケージをビルドできます。詳しくは [apps/desktop](apps/desktop/README.md) を参照してください。

### モバイルアプリ（iOS・Android）

Docker 版とデスクトップアプリがサーバーで、モバイルアプリは殻にすぎません。サーバーに接続し、サーバーが `/m/` で提供するスマートフォン向けの画面を表示します。画面は iOS の作法に沿っており（タブバー、大きなタイトル、グループ化されたリスト、ライトとダーク）、日常の操作だけを載せています：対応が必要なこと、作品の執筆と閲覧（カメラやアルバムから画像を追加）、自分に割り当てられたアカウントへの公開、確認待ちの公開の処理、アカウントのログイン確認とリモートブラウザでのログイン、AI タスクの承認、個人設定。それ以外はパソコンで行います。スマートフォンのブラウザで ThingPrism を開いても同じ画面になります。

[最新のリリース](https://github.com/mqttsnet/thingprism/releases/latest)からダウンロードし、次のどちらかで接続します。

- **QR コードで接続**：パソコンで「设置 → 个人 → 手机 App」（設定 → 個人 → モバイルアプリ）を開き、スマートフォンから届くアドレスを選んで、アプリ（またはカメラ）で QR コードを読み取ります。接続とログインが一度に済みます。コードは 10 分間、1 回だけ有効で、ペアリングした端末はログイン中のデバイスに表示されます。
- **アドレスとパスワード**：サーバーのアドレス（ドメイン、LAN アドレス、Tailscale アドレス）を入力してログインします。

スマートフォンからサーバーに届く必要があります。デスクトップアプリでは、スーパー管理者が同じページで「允许手机连接」（スマートフォンの接続を許可）をオンにすると、サーバーが PC のネットワーク上でポート 8736（変更可）でも待ち受けます。Docker では、LAN で使うときに起動前に `THINGPRISM_BIND=0.0.0.0` を設定します。外出先からは Tailscale を使うか、前段に Nginx と HTTPS を置いてください。ポートをインターネットに転送してはいけません。設定例は[デプロイとアクセス](docs/deployment.md)（中国語）にあります。

- **iOS**：`.ipa` は署名されていません。インストール前に、端末上の自己署名ツール、AltStore や Sideloadly と Apple ID、または自分の証明書で署名してください。
- **Android**：`.apk` をそのままインストールします（Android 8.0 以降）。求められたら、ブラウザやファイルマネージャーからのインストールを許可してください。

自分でビルドする場合は [apps/mobile](apps/mobile/README.md) を参照してください。

### 開発

```bash
make dev       # API のホットリロード + Vite（http://127.0.0.1:5173、セットアップトークン：thingprism-dev）
make dev-mock  # 同上。アカウントのログインと投稿は模擬プラットフォームのページに接続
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
│       ├── runner/         # 実行ノード：ブラウザ環境、ログイン、投稿
│       ├── integrations/   # ブラウザ、プラットフォーム連携、プロキシ、モデル、Web 読み取りと検索
│       └── migrations/     # Alembic（前進のみ）
├── contracts/              # サーバーから生成した OpenAPI ドキュメント
├── e2e/                    # Docker イメージに対する Playwright ブラウザテスト
├── tools/mock-platforms/   # 開発・テスト用の模擬プラットフォームページ
├── deploy/
│   ├── docker/             # 実行イメージ
│   └── compose/            # 個人・チーム・開発用の構成
├── docs/                   # アーキテクチャとリリースの文書（中国語）
└── scripts/                # バージョン同期、スモークテスト、アップグレードのリハーサル、ブランド素材
```

## ドキュメント

| ドキュメント | 内容 |
|--------------|------|
| [アーキテクチャ](docs/architecture.md) | 実行形態、プロセス、実行ノードのプロトコル、技術スタック、ローカル検証 |
| [リリースと保守](docs/release-maintenance.md) | イメージとデスクトップ版のリリース、アップグレード、バックアップ、復旧 |

ドキュメントは中国語で書かれています。コントリビューター向けの規約は [AGENTS.md](AGENTS.md) と [CONTRIBUTING.md](CONTRIBUTING.md) にあります。

## ロードマップ

| マイルストーン | 範囲 | 状態 |
|----------------|------|------|
| M0 プロジェクト基盤 | モノレポ、CI、マイグレーション、OpenAPI 型、最初の管理者、ワークスペース、Docker とデスクトップのビルド | 完了 |
| M1 執筆 | 作品ライブラリ、エディタ、下書きと版、素材、エクスポート | 完了 |
| M2 AI と資料 | モデル設定、構成案と初稿、書き換え、提案、資料 | 完了 |
| M3 プラットフォーム別原稿 | プラットフォーム仕様、別原稿、カバー画像の切り抜き、プラットフォーム別プレビューと書き出し | 完了 |
| M4 アカウントと投稿 | メンバー、アカウント、環境、プロキシ、実行ノード、画面の引き継ぎ、スナップショット、ジョブ、予約投稿 | 完了（模擬プラットフォーム） |
| M5 振り返りと 1.0 | 統計、受領情報、旧データのインポート、診断情報の書き出し、1.0 リリース | 1.0 リリース以外は完了 |
| アカウント運用 | 一括変更、プロキシの一括インポート、ログインチェック、アカウントのタイムライン、一括追加と CSV 書き出し | 完了（0.0.1） |
| AI タスクと MCP | ツールを呼び出す AI タスク（承認、追加の指示、定期実行、テンプレート）、個人アクセストークン付きの MCP サーバー | 完了（0.0.1） |
| 海外プラットフォーム | 9 つのプラットフォームを公式 API で：開発者アプリ、OAuth とアプリパスワードによる認可、トークン更新、サーバーからの投稿 | 完了（模擬 API） |
| 次の段階 | 実際のプラットフォームアカウントでの投稿検証、1.0 リリース | 計画中 |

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
