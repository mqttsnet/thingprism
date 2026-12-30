"""WorkBuddy uses the computer's existing sign-in under ``~/.workbuddy`` (or ``WORKBUDDY_CONFIG_DIR``)."""

from pathlib import Path

from ..base import Homes, Identity, Machine, Shared, ToolCall


class WorkBuddyIsolation:
    private = ("*",)
    shared: tuple[Shared, ...] = ()
    scrub = ("WORKBUDDY_CONFIG_DIR", "WORKBUDDY_USER_DATA_DIR", "CODEBUDDY_AUTH_TOKEN", "CODEBUDDY_API_KEY")

    def original(self, machine: Machine) -> Path:
        return Path(machine.environ.get("WORKBUDDY_CONFIG_DIR") or machine.home / ".workbuddy")

    def environment(self, homes: Homes, machine: Machine) -> dict[str, str]:
        return {}

    def prepare(self, homes: Homes, machine: Machine) -> None:
        pass

    def identity(self, call: ToolCall) -> Identity | None:
        return None
