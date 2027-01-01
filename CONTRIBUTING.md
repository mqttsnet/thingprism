# Contributing to ThingPrism

Thanks for helping. ThingPrism is developed in the open under the MqttsNet community.

## Before you start

- For anything beyond a small fix, open an issue first so the change can be discussed before work starts.
- Read [AGENTS.md](AGENTS.md) for the repository layout and the rules that tests enforce. [.agents/](.agents/README.md) has the rules for each part, how common changes are made, and what went wrong before. It is written for AI coding tools and just as useful for people.

## Workflow

1. Branch from `dev`; pull requests go into `dev`, which reaches `main` only through a release.
2. `make dev` to run the stack with hot reload; `make check` before pushing (CI runs the same checks plus `make test-pg` and the image smoke test).
3. Adding or changing an AI vendor: stay inside its folders (`server/src/thingprism/integrations/providers/<id>/`, `apps/web/src/providers/<id>/`); no other vendor may be affected.
4. Changing an API route or schema: `make openapi` and commit the regenerated contract and types.
5. Changing a model: add an Alembic migration (forward-only) in the same commit, numbered after the newest one on the branch you merge into. If that branch gained a migration since you started, renumber yours to follow it. Released migrations (`server/src/thingprism/migrations/released.txt`) are never edited, renamed or deleted. Then `make image && make upgrade-release`: data written by the published images must survive yours.
6. Changing user-facing flows: run `make image && make e2e` (browser tests on SQLite and PostgreSQL).
7. Changing `apps/desktop` or anything the sidecar bundles: run `make desktop-linux`, or a native build and `apps/desktop/scripts/smoke.mjs`. The Desktop workflow covers macOS and Windows.
8. Keep pull requests focused. Describe the user-visible behavior and how you verified it.
9. Push and open the pull request as soon as the change is done. It is merged only after every check has passed.

## A computer without a screen

There is no package for this yet. From a clone, `uv run --project server thingprism runner --join '<link>'` connects the computer to a server, with the link from Settings → Computers → Connect a computer; `--list` and `--leave` show and end it. The official tools have to be installed there.

## Scope we will not accept

Browser fingerprint spoofing, anti-detection, captcha solving, scraping, private chat protocols, reselling or sharing subscriptions, reading or copying the sign-ins of official programs, and anything that stores real account credentials or user content in the repository.

## License

By contributing you agree that your contributions are licensed under the [Apache License 2.0](LICENSE).
