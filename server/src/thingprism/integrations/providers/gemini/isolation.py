"""Gemini CLI uses ``~/.gemini`` for the sign-in already on this computer."""

from pathlib import Path

from ..base import Homes, Identity, Machine, Shared, ToolCall


class GeminiIsolation:
    private = ("*",)
    shared: tuple[Shared, ...] = ()
    scrub = ("GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GEMINI_BASE_URL")

    def original(self, machine: Machine) -> Path:
        return machine.home / ".gemini"

    def environment(self, homes: Homes, machine: Machine) -> dict[str, str]:
        return {}

    def prepare(self, homes: Homes, machine: Machine) -> None:
        pass

    def identity(self, call: ToolCall) -> Identity | None:
        return None
