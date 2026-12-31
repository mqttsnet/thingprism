"""TRAE currently adopts the computer's existing sign-in under ``~/.trae``."""

from pathlib import Path

from ..base import Homes, Identity, Machine, Shared, ToolCall


class TraeIsolation:
    private = ("*",)
    shared: tuple[Shared, ...] = ()
    scrub = ("TRAE_USER_DATA_DIR", "TRAE_API_KEY")

    def original(self, machine: Machine) -> Path:
        return machine.home / ".trae"

    def environment(self, homes: Homes, machine: Machine) -> dict[str, str]:
        return {}

    def prepare(self, homes: Homes, machine: Machine) -> None:
        pass

    def identity(self, call: ToolCall) -> Identity | None:
        return None
