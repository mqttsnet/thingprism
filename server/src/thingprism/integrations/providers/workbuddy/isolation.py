"""One WorkBuddy / CodeBuddy account, one ``CODEBUDDY_CONFIG_DIR`` / ``WORKBUDDY_CONFIG_DIR``."""

from pathlib import Path

from ..base import Homes, Identity, Machine, Shared, ToolCall

CODEBUDDY_HOME = "CODEBUDDY_CONFIG_DIR"
WORKBUDDY_HOME = "WORKBUDDY_CONFIG_DIR"


class WorkBuddyIsolation:
    private = (
        "auth*",
        "credentials*",
        ".credentials*",
        "models.json",
        "settings.json",
        "sessions*",
        "history*",
        "logs",
        "cache",
        "tmp",
        "*.sqlite*",
        "*.db*",
    )
    shared = (
        Shared(name="skills", group="skills"),
        Shared(name="mcp.json", group="mcp", kind="file"),
        Shared(name="CODEBUDDY.md", group="settings", kind="file"),
    )
    scrub = (
        CODEBUDDY_HOME,
        WORKBUDDY_HOME,
        "WORKBUDDY_USER_DATA_DIR",
        "CODEBUDDY_AUTH_TOKEN",
        "CODEBUDDY_API_KEY",
    )

    def original(self, machine: Machine) -> Path:
        return Path(
            machine.environ.get(WORKBUDDY_HOME)
            or machine.environ.get(CODEBUDDY_HOME)
            or machine.home / ".workbuddy"
        )

    def environment(self, homes: Homes, machine: Machine) -> dict[str, str]:
        if homes.account is not None:
            folder = str(homes.account)
            return {CODEBUDDY_HOME: folder, WORKBUDDY_HOME: folder}
        chosen = {name: machine.environ.get(name) for name in (CODEBUDDY_HOME, WORKBUDDY_HOME)}
        return {name: value for name, value in chosen.items() if value}

    def prepare(self, homes: Homes, machine: Machine) -> None:
        homes.used.mkdir(parents=True, exist_ok=True, mode=0o700)

    def identity(self, call: ToolCall) -> Identity | None:
        return None
