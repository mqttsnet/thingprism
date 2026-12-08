# ThingPrism

**English** | [简体中文](README.zh-CN.md)

A self-hosted, AI-assisted content operations workbench: write and revise rich text-and-image works, derive platform-specific versions, run each platform account in its own isolated browser environment with its own proxy, publish safely, and review results. Built for individuals and small teams.

> **Status: early development (M0 — project skeleton).** The authoring workflow lands in M1. See the [roadmap](docs/product-blueprint.md#5-分期与验收).

## Principles

- **Works and revisions first.** Saved revisions are immutable. Publishing freezes a snapshot, so later edits never change what was queued or submitted.
- **Never double-publish.** If a submission's outcome is unknown, the job waits for human confirmation. It is never retried automatically and never switched to another channel.
- **Accounts stay isolated.** Each platform account has its own browser environment and proxy, and only one operation can use an account at a time. Team members can take over a session without ever seeing its cookies.
- **Humans stay in the loop.** Logins, verifications and captchas are handed to a person. ThingPrism does no fingerprint spoofing, anti-detection, or scraping.

## Quick start (Docker, personal mode)

```bash
make image   # build thingprism:local
make up      # run it with deploy/compose/compose.yaml
```

Open <http://127.0.0.1:8736> and create the first admin with the setup token. Print the token with:

```bash
docker compose -f deploy/compose/compose.yaml exec thingprism cat /data/setup-token
```

## Development

Requirements: Docker, and optionally Node 22/24 (with corepack) and [uv](https://docs.astral.sh/uv/). Backend commands run in the dev container when `uv` is not installed.

```bash
make dev        # api with hot reload + Vite at http://127.0.0.1:5173 (setup token: thingprism-dev)
make check      # lint, types, tests, OpenAPI contract, version sync
make test-pg    # backend tests against PostgreSQL
make image && make smoke
```

Repository layout, module rules and conventions: [AGENTS.md](AGENTS.md) · [CONTRIBUTING.md](CONTRIBUTING.md)

## Documentation

- [Product blueprint](docs/product-blueprint.md): scope, domain model, repository layout, milestones
- [Architecture](docs/architecture.md): deployment modes, processes, tech stack, local verification
- [Release and maintenance](docs/release-maintenance.md): image releases, upgrades, recovery
- [Design review](docs/design-review.md): why the plan looks the way it does
- [Development handoff](docs/claude-handoff.md): milestone tasks and acceptance

## License

[Apache-2.0](LICENSE). Use ThingPrism only with accounts you own or are authorized to operate, and follow each platform's terms of service.
