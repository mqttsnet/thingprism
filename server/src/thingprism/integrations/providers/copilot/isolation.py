"""The sign-in of this computer, used where it is. Nothing is kept apart, because nothing surely can be."""

from pathlib import Path

from ..base import Homes, Identity, Machine, Shared, ToolCall

HOME = "COPILOT_HOME"


class CopilotIsolation:
    private = ("*",)
    """No account ever gets a copy or a link of anything here."""
    shared: tuple[Shared, ...] = ()
    scrub = (
        # Each is taken instead of the sign-in, without a word: another account, or another service.
        "COPILOT_GITHUB_TOKEN",
        "GH_TOKEN",
        "GITHUB_TOKEN",
        "COPILOT_PROVIDER_*",
        "COPILOT_PROVIDERS_CONFIG",
        "COPILOT_OFFLINE",
        # What the tool may do without asking is decided in its window, not by a forgotten variable.
        "COPILOT_ALLOW_ALL",
    )

    def original(self, machine: Machine) -> Path:
        return Path(machine.environ.get(HOME) or machine.home / ".copilot")

    def environment(self, homes: Homes, machine: Machine) -> dict[str, str]:
        return {}  # where the user has moved it stays as it is

    def prepare(self, homes: Homes, machine: Machine) -> None:
        pass  # its directory is its own business

    def identity(self, call: ToolCall) -> Identity | None:
        return None  # only the tool itself can tell, see ``tells_identity``
