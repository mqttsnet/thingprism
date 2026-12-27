"""One Kimi Code account, one ``KIMI_CODE_HOME``. The sign-in is a file in there (``credentials/``), on
every system, so nothing is left in a keychain that accounts would share."""

from pathlib import Path

from ..base import Homes, Identity, Machine, Shared, ToolCall

HOME = "KIMI_CODE_HOME"
FORMER_HOME = "KIMI_SHARE_DIR"
"""The same for the program's predecessor, which is called ``kimi`` as well and does not know the other
variable. Where only that one is installed, it must not touch the user's own sign-in either."""


class KimiIsolation:
    private = (
        "credentials",
        "config.toml",  # signing in writes its provider there, and people keep API keys in it
        "server.token",
        "sessions",
        "session_index.jsonl",
        "database",
        "locks",
        "user-history",
        "worktrees",
        "logs",
        "updates",
        "bin",
    )
    shared = (
        Shared(name="skills", group="skills"),
        Shared(name="plugins", group="skills"),
        Shared(name="mcp.json", group="mcp", kind="file"),
        Shared(name="AGENTS.md", group="settings", kind="file"),
        Shared(name="tui.toml", group="settings", kind="file"),
    )
    scrub = (
        HOME,
        FORMER_HOME,
        # Another place to sign in at, another service, or a model with a key of its own.
        "KIMI_CODE_OAUTH_HOST",
        "KIMI_OAUTH_HOST",
        "KIMI_CODE_BASE_URL",
        "KIMI_BASE_URL",
        "KIMI_API_KEY",
        "KIMI_MODEL_*",
    )

    def original(self, machine: Machine) -> Path:
        return Path(machine.environ.get(HOME) or machine.home / ".kimi-code")

    def environment(self, homes: Homes, machine: Machine) -> dict[str, str]:
        if homes.account is not None:
            return {HOME: str(homes.account), FORMER_HOME: str(homes.account)}
        chosen = {name: machine.environ.get(name) for name in (HOME, FORMER_HOME)}
        return {name: value for name, value in chosen.items() if value}

    def prepare(self, homes: Homes, machine: Machine) -> None:
        homes.used.mkdir(parents=True, exist_ok=True, mode=0o700)

    def identity(self, call: ToolCall) -> Identity | None:
        """Whether somebody is signed in: signing out removes the file. Who it is stands only inside it,
        next to the tokens, and nothing in there is read."""
        try:
            kept = [p for p in (call.homes.used / "credentials").glob("*.json") if p.stat().st_size > 2]
        except OSError:
            return None
        return Identity() if kept else None
