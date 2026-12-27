# ThingPrism server

Python package `thingprism`: the HTTP API, its background work, and the runner that starts the official
tools on a computer (`thingprism runner`).

```bash
uv sync
uv run thingprism migrate
uv run thingprism api --reload
uv run pytest
```

See the repository root `README.md`, `docs/architecture.md`, and `AGENTS.md` for conventions.
