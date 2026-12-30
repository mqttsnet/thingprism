"""One Gemini CLI account, one ``GEMINI_CLI_HOME`` directory (default ``~/.gemini``)."""

from pathlib import Path

from ..base import Homes, Identity, Machine, Shared, ToolCall

HOME = "GEMINI_CLI_HOME"


class GeminiIsolation:
    private = ("*",)
    shared: tuple[Shared, ...] = ()
    scrub = (HOME, "GEMINI_API_KEY", "GOOGLE_API_KEY", "GOOGLE_GEMINI_BASE_URL", "GEMINI_MODEL")

    def original(self, machine: Machine) -> Path:
        base = machine.environ.get(HOME)
        return (Path(base) / ".gemini") if base else (machine.home / ".gemini")

    def environment(self, homes: Homes, machine: Machine) -> dict[str, str]:
        if homes.account is not None:
            return {HOME: str(homes.account)}
        chosen = machine.environ.get(HOME)
        return {HOME: chosen} if chosen else {}

    def prepare(self, homes: Homes, machine: Machine) -> None:
        target = (homes.used / ".gemini") if homes.account is not None else homes.used
        target.mkdir(parents=True, exist_ok=True, mode=0o700)

    def identity(self, call: ToolCall) -> Identity | None:
        """Whether a local Gemini CLI sign-in or config exists, without reading tokens."""
        roots = (call.homes.used, call.homes.used / ".gemini")
        for root in roots:
            for name in ("oauth_creds.json", "google_accounts.json", ".env", "settings.json"):
                try:
                    if (root / name).stat().st_size > 2:
                        return Identity()
                except OSError:
                    continue
        return None
