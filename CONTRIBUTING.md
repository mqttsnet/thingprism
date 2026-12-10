# Contributing to ThingPrism

Thanks for helping. ThingPrism is developed in the open under the MqttsNet community.

## Before you start

- For anything beyond a small fix, open an issue first so the change fits the [milestones](docs/product-blueprint.md#5-分期与验收).
- Read [AGENTS.md](AGENTS.md) for the repository layout and the rules that tests enforce.

## Workflow

1. Branch from `dev`; pull requests go into `dev`, which reaches `main` only through a release.
2. `make dev` to run the stack with hot reload; `make check` before pushing (CI runs the same checks plus `make test-pg` and the image smoke test).
3. Changing an API route or schema: `make openapi` and commit the regenerated contract and types.
4. Changing a model: add an Alembic migration (forward-only) in the same commit, numbered after the newest one on the branch you merge into. If that branch gained a migration since you started, renumber yours to follow it. Released migrations (`server/src/thingprism/migrations/released.txt`) are never edited, renamed or deleted. Then `make image && make upgrade-release`: data written by the published images must survive yours.
5. Changing user-facing flows: run `make image && make e2e` (browser tests on SQLite and PostgreSQL).
6. Changing `apps/desktop` or anything the sidecar bundles: run `make desktop-linux`, or a native build and `apps/desktop/scripts/smoke.mjs`. The Desktop workflow covers macOS and Windows.
7. Keep pull requests focused. Describe the user-visible behavior and how you verified it.
8. Push and open the pull request as soon as the change is done. It is merged only after every check has passed.

## Scope we will not accept

Browser fingerprint spoofing, anti-detection, captcha solving, platform scraping, and anything that stores real account credentials or user content in the repository.

## License

By contributing you agree that your contributions are licensed under the [Apache License 2.0](LICENSE).
