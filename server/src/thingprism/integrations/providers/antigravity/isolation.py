"""The sign-in of this computer, used where it is. Nothing is kept apart, because nothing can be."""

from pathlib import Path

from ..base import Homes, Identity, Machine, Shared, ToolCall
from ..common.run import run


class AntigravityIsolation:
    private = ("*",)
    """No account ever gets a copy or a link of anything here."""
    shared: tuple[Shared, ...] = ()
    scrub = ("GEMINI_API_KEY", "GOOGLE_GEMINI_BASE_URL")
    """Either makes it another account, or another service."""

    def original(self, machine: Machine) -> Path:
        return machine.home / ".gemini" / "antigravity-cli"

    def environment(self, homes: Homes, machine: Machine) -> dict[str, str]:
        return {}

    def prepare(self, homes: Homes, machine: Machine) -> None:
        pass  # its directory is its own business

    def identity(self, call: ToolCall) -> Identity | None:
        """``agy login --status`` ends with 0 when somebody is signed in and with 1 when nobody is. It does
        not say who, so there is nothing to compare later (``tells_identity``)."""
        return Identity() if is_signed_in(call) else None


def is_signed_in(call: ToolCall) -> bool:
    # From the home directory: its own may not be there before it was first used.
    return run(call, ["login", "--status"], cwd=call.machine.home).code == 0
