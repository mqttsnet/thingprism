# ThingPrism — notes for contributors and coding agents

ThingPrism is a hub for AI accounts: quota, pools, a proxy and a separate space per account, starting the official tools (工作), their web chats (对话), and a gateway for other apps.

Read [docs/architecture.md](docs/architecture.md) before changing behavior, and [docs/release-maintenance.md](docs/release-maintenance.md) before touching releases, upgrades or migrations.

## Layout

| Path | What lives there |
| --- | --- |
| `apps/web/` | Vue 3 + TypeScript SPA. `src/app/` holds startup, router, auth and layout. `src/features/<name>/` holds one product area; its `routes.ts` is picked up automatically. `src/providers/<id>/` holds what only one AI vendor shows. `src/shared/` holds UI, icons, motion, the API client and helpers. |
| `apps/desktop/` | Tauri 2 shell. It starts the server as a sidecar (`sidecar/`, frozen with PyInstaller) and loads the web UI from it. Keep product logic out of the shell. |
| `apps/mobile/` | Capacitor 8 shell for iOS and Android. A bundled connect page (`www/`) opens the user's server, whose web UI then runs in the app; the phone layout is the web app's `src/app/phone/` (below 760px). Keep product logic out of the shell. |
| `e2e/` | Playwright browser tests run against the built image in Docker (`e2e/run.sh`). |
| `server/src/thingprism/` | Python package. `core/` (config, db, ids, errors, reasons, redact, trace, security, migrations), `modules/<name>/` (`api.py`, `service.py`, `models.py`, `schemas.py`), `integrations/` (`providers/<id>/` one folder per AI tool, API or site; `proxies`, `ip_quality`, `llm` for the gateway, `toolkit`, `web`), `runner/` (runs on the user's computer: account directories, starting and stopping official tools), `migrations/` (Alembic), `cli.py`, `app.py`. |
| `contracts/` | `openapi.json` and `reasons.json` generated from the server. Never edit them by hand: run `make openapi`. |
| `deploy/` | `docker/Dockerfile`, `compose/compose.yaml` (personal), `compose/compose.dev.yaml` (development). |
| `scripts/` | Version sync, image smoke test, upgrade rehearsals (`upgrade.sh`, `upgrade-release.sh` with the published images in `upgrade-from.txt`), released-migration check. |
| `docs/` | Architecture and release/upgrade docs (Chinese), release notes, README images. |

## Rules that tests enforce

- **Module boundaries** (`server/tests/test_architecture.py`): a module imports another module only through its `service` or `schemas`. `core/`, `integrations/` and `runner/` never import `modules/`.
- **One vendor never affects another** (`server/tests/test_provider_rules.py`, `apps/web/src/providers/registry.test.ts`): everything particular to a vendor lives in its own folder on both sides. A provider folder imports only `providers/base.py` and `providers/common/`, never another provider. Shared code asks what a provider can do and never names one. Additions to `base.py` and `common/` need defaults.
- **Every reason has a code** (`core/reasons.py`): states, refusals and errors people read are a `Reason` with a registered code and parameters. The web translates the code; the Chinese text is the fallback.
- **Models match migrations** (`test_models_match_migrations`): every model change ships with an Alembic migration in `server/src/thingprism/migrations/versions/`. Migrations are forward-only.
- **One migration history** (`server/tests/test_migrations.py`): revisions are numbered `0001`, `0002`, … with one file per number and a single head. Two branches that each add a migration both take the next number, so the one merged second must move its migration after the other's and renumber it (file name, `revision`, `down_revision`) before merging. Never reuse a number for something else.
- **Released migrations never change** (`migrations/released.txt`): the migrations of a published image are listed there with their SHA-256. Never edit, rename or delete one; change the schema with a new migration. `make release-migrations` adds the new ones before a release, and the Release workflow refuses to publish unlisted ones.
- **Releases come from main** (`.github/workflows/release.yml`): every release has a new `VERSION`, and `latest` only moves forward along main. Never push `X.Y.Z`, `X.Y` or `latest` to Docker Hub by hand or from another branch: users on `latest` would get a build that cannot read their data. One run publishes the image and the desktop installers together on the GitHub release, after CI, the image checks and the desktop builds all pass; run it without `publish` on a branch to rehearse a change to the release pipeline (`scripts/release/`, `desktop.yml`).
- **Contract is current** (`make check-contracts`): after changing any route or schema, run `make openapi` and commit `contracts/openapi.json` together with `apps/web/src/shared/api/generated/schema.d.ts`.
- **Version is in sync**: `VERSION` is the single source of truth. Run `make version-sync` after editing it.
- **Commit before responding** (`test_sessions_commit_before_the_response_is_sent`): routes take the database session as `thingprism.core.db.DB`, never `Depends(get_session)`. FastAPI's default dependency scope would commit after the response is sent.

## Conventions

- Every workspace-scoped table has a `workspace_id`. Every workspace-scoped route lives under `/api/workspaces/{workspace_id}/…` and checks a permission. Its router declares the workspace feature it belongs to, `dependencies=[Depends(requires_feature(Feature.X))]` (`test_workspace_routes_declare_their_feature`); MCP tools carry the same `feature`. Roles are owner, admin, member and viewer. The permission catalogue (`<domain>.<action>`, risk, minimum role) is `modules/workspace/permissions.py`; a new kind of action gets a key there.
- A computer belongs to the person who paired it. Everything that acts on a computer (start, stop, sign in, apply a skill) goes through the one check in `modules/devices/service.py`.
- Platform roles (`users.platform_role`: superadmin, admin, user) are about the installation: users, sign-up, and each workspace's features and limits. They never open a workspace's content; platform-admin routes live in `modules/admin` and depend on `identity.PlatformAdmin` or `identity.SuperAdmin`.
- IDs are UUIDv7 (`thingprism.core.ids.uuid7`). Timestamps are timezone-aware UTC (`thingprism.core.db.utcnow`).
- Errors are raised as `AppError` subclasses and returned as `{"error": {"code", "message", "details"}}`. User-facing messages are in Chinese. Codes are snake_case English.
- Interface languages: everything people read exists in Simplified Chinese and English: pages, errors, notifications, logs, the tray. An area's texts live in a `messages.ts` next to it (`defineMessages` from `shared/i18n`, every language in `LOCALES`), used through vue-i18n's `useI18n().t`; tests fail on a missing key. The setting is 设置 → 通用 → 界面语言 and follows the system by default. Never build a sentence from fragments.
- Cookie-authenticated, state-changing requests must send `X-CSRF-Token`. The web client adds it automatically.
- Frontend: Naive UI components; server state goes through TanStack Vue Query or the session store. Use the generated types (`Schemas['…']`) and never hand-write API types.
- Look and feel: colours, radius and fonts are defined once (`apps/web/src/app/theme.ts` and `src/app/styles/`); components use the `--tp-*` variables, never hard-coded colours. Icons of vendors, applications and countries are files under `src/assets/icons/`, one per name, used through `shared/ui/Icon.vue` and `Flag.vue`. Everything shown as a card is a `CardModel` drawn by `src/shared/ui/card/` (its look is only in `card.css`); a feature describes its card and writes no styles for it. Motion follows `src/shared/motion/` and respects reduced motion. A feature plugs into the shell without editing it: `meta.nav` places a page in the rail, `meta.settings` in the settings menu, `meta.open` mounts it outside any workspace. The rail holds only what is used every day; everything else goes into the settings menu. System features (notifications, badge) go through `src/shared/native/`.
- Stay on TypeScript 5.9. vue-tsc 3.4 crashes on TypeScript 7, and typescript-eslint 8 supports only TS < 6.1.
- Outbound HTTP goes through `integrations/`. A user-supplied address is reached only through `integrations/web/addresses.py`: public addresses always, the installation's own network only where its setting allows it (one's own computer, never by default on a team server), link-local and cloud metadata addresses never. API keys, proxy passwords and two-step secrets are sealed with `core/crypto.py` (`SecretBox`) and shown only as a hint.
- Sign-ins of subscriptions are made and kept by the official programs, in a directory of their own per account. ThingPrism never reads, copies, sends or logs a token or a cookie, and never sends a subscription's sign-in through the gateway: the gateway uses API keys. The one exception: people can move a sign-in of their own to another of their computers (`modules/transfer`). It is moved, not copied: set aside at the source first and deleted there after the handover, sealed on the computer so that the server cannot open it, never logged.
- An account with a proxy never connects directly. When the proxy is down or its country changed, the start or request fails with a reason.
- Usage is counted in tokens as the vendor reported them, in separate classes, never estimated and never as money.
- Every action a user starts is one `trace` (`core/trace.py`): steps, reason, and what helps. Text goes through `core/redact.py` before it is stored or shown; code that handles a secret wraps it in `hiding`. Conversations are never logged.
- Files written by others (settings of Codex, Claude Code, CC Switch) are changed only where we own the entry, atomically, after a backup, and never overwritten when they changed meanwhile.
- Do not add fingerprint spoofing, anti-detection, captcha solving, scraping, private chat protocols, or sharing one person's subscription with others.
- Tests never use a real account, a real AI service or the developer's own `~/.codex`, `~/.claude` and the like. `server/tests/fake_tools` has stand-ins for the official programs.
- Code or data adapted from another project is named in the file and in `THIRD_PARTY_NOTICES.md`. Only MIT, BSD, Apache-2.0 and similar licences.
- Never commit real account data, cookies, API keys or user content. Fixtures must be anonymized.

## Finishing a change

- The repository is public. Research notes, studies of other products or reference projects, design proposals, plans and handoff notes are not committed: keep them outside the repository. `docs/` documents only what is built and how to release and maintain it.
- Branch from `dev` and open the pull request into `dev`. `dev` reaches `main` only through a release (docs/release-maintenance.md).
- When a change is done, commit it, push the branch and open the pull request in the same session. Commits that exist only on a local branch or in a worktree are lost when the worktree is removed.
- Merge only after every check on the pull request has passed. Fix a failing check; re-run a job only when it never got a runner (cancelled with no steps). Never merge over a red check.
- A session that hands work to other sessions passes these rules on in its brief.

## Commands

`make help` lists everything. The essentials: `make dev`, `make check`, `make test-pg`, `make image && make smoke && make upgrade-release && make e2e`, and `make desktop-linux` for the Linux desktop packages. Native desktop builds: `pnpm --filter @thingprism/desktop build` (see apps/desktop/README.md). Mobile apps: `pnpm --filter @thingprism/mobile ios` (unsigned IPA) and `… android` (APK); see apps/mobile/README.md.
