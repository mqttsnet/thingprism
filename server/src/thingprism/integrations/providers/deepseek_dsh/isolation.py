"""One DeepSeek Harness account, one ``DSH_HOME`` directory (default ``~/.dsh``)."""

from pathlib import Path

from ..base import Homes, Identity, Machine, Shared, ToolCall

HOME = "DSH_HOME"


class DeepSeekDshIsolation:
    private = (
        ".credentials*",
        "credentials*",
        ".env",
        "settings.yaml",
        "profiles",
        "sessions*",
        "logs",
        "cache",
        "tmp",
        "*.sqlite*",
        "*.db*",
    )
    shared = (
        Shared(name="skills", group="skills"),
        Shared(name="mcp.json", group="mcp", kind="file"),
        Shared(name="AGENTS.md", group="settings", kind="file"),
    )
    scrub = (HOME, "DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL", "DEEPSEEK_AUTH_*")

    def original(self, machine: Machine) -> Path:
        return Path(machine.environ.get(HOME) or machine.home / ".dsh")

    def environment(self, homes: Homes, machine: Machine) -> dict[str, str]:
        if homes.account is not None:
            return {HOME: str(homes.account)}
        chosen = machine.environ.get(HOME)
        return {HOME: chosen} if chosen else {}

    def prepare(self, homes: Homes, machine: Machine) -> None:
        homes.used.mkdir(parents=True, exist_ok=True, mode=0o700)

    def identity(self, call: ToolCall) -> Identity | None:
        """Whether a local DeepSeek Harness configuration exists, without reading secrets."""
        for name in (".credentials.yaml", ".env", "settings.yaml"):
            try:
                if (call.homes.used / name).stat().st_size > 2:
                    return Identity()
            except OSError:
                continue
        return None
