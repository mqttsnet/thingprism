# ThingPrism — notes for contributors and coding agents

Read [docs/architecture.md](docs/architecture.md) before changing behavior, and [docs/release-maintenance.md](docs/release-maintenance.md) before touching releases, upgrades or migrations.

## Layout

| Path | What lives there |
| --- | --- |
| `apps/web/` | Vue 3 + TypeScript SPA. `src/app/` holds startup, router, auth and layout. `src/features/<name>/` holds one product area; its `routes.ts` is picked up automatically. `src/shared/` holds UI, the API client and helpers. |
| `apps/desktop/` | Tauri 2 shell. It starts the server as a sidecar (`sidecar/`, frozen with PyInstaller) and loads the web UI from it. Keep product logic out of the shell. |
| `apps/phone/` | The phone app the server serves at `/m/` (Ionic Vue 9, iOS mode). Built into the web app's `dist/m/` (`pnpm --filter '@thingprism/phone...' build`), so it ships wherever the web UI does. `@/` is the web app's `src/`: it uses the web app's API client, generated types and data modules, never copies. Routine operations only; phone-width browsers opening the web app are sent here (`apps/web/src/app/phoneApp.ts`). |
| `apps/mobile/` | Capacitor 8 shell for iOS and Android. A bundled connect page (`www/`) opens the user's server at `/m/` (address, QR pairing link, scan); native code only routes `thingprism://pair` links to that page. Keep product logic out of the shell. |
| `e2e/` | Playwright browser tests run against the built image in Docker (`e2e/run.sh`). |
| `server/src/thingprism/` | Python package. `core/` (config, db, ids, errors, security, migrations), `modules/<name>/` (`api.py`, `service.py`, `models.py`, `schemas.py`), `migrations/` (Alembic), `cli.py`, `app.py`, `runner/` (the runner), `integrations/` (browser, platforms, official, llm, web). The old app's importer is `modules/legacy/`. |
| `contracts/` | `openapi.json` generated from the server. Never edit it by hand: run `make openapi`. |
| `deploy/` | `docker/Dockerfile`, `compose/compose.yaml` (personal), `compose/compose.dev.yaml` (development). |
| `scripts/` | Version sync, image smoke test, upgrade rehearsals (`upgrade.sh`, `upgrade-release.sh` with the published images in `upgrade-from.txt`), released-migration check. |
| `docs/` | Architecture and release/upgrade docs (Chinese), release notes, README images. |

## Rules that tests enforce

- **Module boundaries** (`server/tests/test_architecture.py`): a module imports another module only through its `service` or `schemas`. `core/`, `integrations/` and `runner/` never import `modules/`.
- **Models match migrations** (`test_models_match_migrations`): every model change ships with an Alembic migration in `server/src/thingprism/migrations/versions/`. Migrations are forward-only.
- **One migration history** (`server/tests/test_migrations.py`): revisions are numbered `0001`, `0002`, … with one file per number and a single head. Two branches that each add a migration both take the next number, so the one merged second must move its migration after the other's and renumber it (file name, `revision`, `down_revision`) before merging. Never reuse a number for something else.
- **Released migrations never change** (`migrations/released.txt`): the migrations of a published image are listed there with their SHA-256. Never edit, rename or delete one; change the schema with a new migration. `make release-migrations` adds the new ones before a release, and the Release workflow refuses to publish unlisted ones.
- **Releases come from main** (`.github/workflows/release.yml`): every release has a new `VERSION`, and `latest` only moves forward along main. Never push `X.Y.Z`, `X.Y` or `latest` to Docker Hub by hand or from another branch: users on `latest` would get a build that cannot read their data. One run publishes the image and the desktop installers together on the GitHub release, after CI, the image checks and the desktop builds all pass; run it without `publish` on a branch to rehearse a change to the release pipeline (`scripts/release/`, `desktop.yml`).
- **Contract is current** (`make check-contracts`): after changing any route or schema, run `make openapi` and commit `contracts/openapi.json` together with `apps/web/src/shared/api/generated/schema.d.ts`.
- **Version is in sync**: `VERSION` is the single source of truth. Run `make version-sync` after editing it.
- **Commit before responding** (`test_sessions_commit_before_the_response_is_sent`): routes take the database session as `thingprism.core.db.DB`, never `Depends(get_session)`. FastAPI's default dependency scope would commit after the response is sent.

## Conventions

- Every workspace-scoped table has a `workspace_id`. Every workspace-scoped route lives under `/api/workspaces/{workspace_id}/…` and depends on `require_role(Role.X)`. Its router declares the workspace feature it belongs to, `dependencies=[Depends(requires_feature(Feature.X))]` (`test_workspace_routes_declare_their_feature`); agent and MCP tools carry the same `feature`. The permission catalogue (`<domain>.<action>`, risk, minimum role) is `modules/workspace/permissions.py`; a new kind of action gets a key there.
- Platform roles (`users.platform_role`: superadmin, admin, user) are about the installation: users, sign-up, and each workspace's features and limits. They never open a workspace's content; platform-admin routes live in `modules/admin` and depend on `identity.PlatformAdmin` or `identity.SuperAdmin`.
- IDs are UUIDv7 (`thingprism.core.ids.uuid7`). Timestamps are timezone-aware UTC (`thingprism.core.db.utcnow`).
- Errors are raised as `AppError` subclasses and returned as `{"error": {"code", "message", "details"}}`. User-facing messages are in Chinese. Codes are snake_case English.
- Interface languages: the web app is being translated one area at a time. An area's texts live in a `messages.ts` next to it (`defineMessages` from `shared/i18n`, every language in `LOCALES`, today `zh-CN` and `en`; `app/i18n.test.ts` checks the keys match), used through vue-i18n's `useI18n().t`. The language follows the browser. Untranslated pages stay Chinese. Server messages stay Chinese; give the client a `code` it can translate.
- Cookie-authenticated, state-changing requests must send `X-CSRF-Token`. The web client adds it automatically.
- Frontend: Naive UI components; server state goes through TanStack Vue Query or the session store. Use the generated types (`Schemas['…']`) and never hand-write API types.
- Look and feel: colours, radius and fonts are defined once in `apps/web/src/app/theme.ts` (coral `#FB9678` for actions, cyan `#03C9D7` for the current location; light and dark). Components use Naive UI's theme or the `--tp-*` CSS variables, never hard-coded colours. Icons come from `@tabler/icons-vue`. Pages start with `shared/ui/PageHeader.vue`. A feature plugs into the shell without editing it: `meta.nav` (section, label, order, icon, minRole) places a page in the side navigation, whose sections are declared once in `src/app/navigation.ts`; `meta.settings` makes it a settings page (`platformRole` for platform administration); `meta.open` mounts it outside any workspace (invitation links). The workspace feature of each feature folder is listed once in `src/app/workspaceFeatures.ts`; its pages, commands and workbench items are hidden where that feature is off. A feature's `dashboard.ts` adds workbench stats, setup steps and panels, its `commands.ts` adds 新建 entries, palette commands and search, and its `shell.ts` adds parts of the frame around every page (header buttons, banners, background components; see `src/app/shell.ts`). System features (notifications, badge) go through `src/shared/native/`, which picks the browser or desktop way. The phone app (`apps/phone`) uses Ionic components in iOS mode instead of Naive UI, with the same tokens (`apps/phone/src/theme.ts`), Tabler icons and texts in `messages.ts`; a phone page lists and edits with inset grouped lists, one primary action per screen.
- Stay on TypeScript 5.9. vue-tsc 3.4 crashes on TypeScript 7, and typescript-eslint 8 supports only TS < 6.1.
- Documents are Tiptap JSON checked by `server/src/thingprism/modules/content/document.py`. A new node or mark type is added there, in `render.py` (exports), in `apps/web/src/shared/ui/DocView.ts` and in the editor extensions, in one change.
- Outbound HTTP goes through `integrations/` (`llm`, `web`, `official`). Overseas platforms are published only through their official APIs (`integrations/official`, one connector per platform); their tokens and developer app secrets are sealed like API keys, and tests point them at `tools/mock-platforms/official.py` with `THINGPRISM_OFFICIAL_ORIGINS`. Pages saved as sources are fetched with `integrations/web/fetch.py`, which only connects to public addresses; never fetch a user-supplied URL another way. Stored API keys are sealed with `core/crypto.py` (`SecretBox`) and shown only as a hint.
- AI never edits a document directly: model output becomes a Suggestion, and accepting it records an `ai_before` and an `ai_accept` revision. Browser tests script the model through `e2e/tests/mock-services.ts`.
- Do not add fingerprint spoofing, anti-detection, captcha solving or platform scraping.
- Never commit real account data, cookies, API keys or user content. Fixtures must be anonymized.

## Finishing a change

- The repository is public. Research notes, studies of other products or reference projects, design proposals, plans and handoff notes are not committed: keep them outside the repository. `docs/` documents only what is built and how to release and maintain it.
- Branch from `dev` and open the pull request into `dev`. `dev` reaches `main` only through a release (docs/release-maintenance.md).
- When a change is done, commit it, push the branch and open the pull request in the same session. Commits that exist only on a local branch or in a worktree are lost when the worktree is removed.
- Merge only after every check on the pull request has passed. Fix a failing check; re-run a job only when it never got a runner (cancelled with no steps). Never merge over a red check.
- A session that hands work to other sessions passes these rules on in its brief.

## Commands

`make help` lists everything. The essentials: `make dev`, `make check`, `make test-pg`, `make image && make smoke && make upgrade-release && make e2e`, and `make desktop-linux` for the Linux desktop packages. Native desktop builds: `pnpm --filter @thingprism/desktop build` (see apps/desktop/README.md). Mobile apps: `pnpm --filter @thingprism/mobile ios` (unsigned IPA) and `… android` (APK); see apps/mobile/README.md.
