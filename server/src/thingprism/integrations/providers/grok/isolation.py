"""One Grok account, one ``GROK_HOME``. The sign-in is a file in there (``auth.json``) on every system."""

from pathlib import Path

from ..base import Homes, Identity, Machine, Shared, ToolCall
from .servers import carry_servers

HOME = "GROK_HOME"
SIGN_IN = "auth.json"


class GrokIsolation:
    private = (
        SIGN_IN,
        "mcp_credentials.json",
        # People keep API keys and other services in it, and those come before the sign-in. Only the MCP
        # servers are taken over, see servers.py.
        "config.toml",
        "managed_config.toml",
        "requirements.toml",
        "sessions",
        "memory",
        "logs",
        "bin",
    )
    shared = (
        Shared(name="skills", group="skills"),
        Shared(name="plugins", group="skills"),
        Shared(name="agents", group="skills"),
        Shared(name="AGENTS.md", group="settings", kind="file"),
        Shared(name="pager.toml", group="settings", kind="file"),
        Shared(name="lsp.json", group="settings", kind="file"),
    )
    scrub = (
        HOME,
        # Another sign-in, another service, or settings laid over those of the account.
        "XAI_*",
        "GROK_AUTH_*",
        "GROK_OIDC_*",
        "GROK_DEPLOYMENT_KEY",
        "GROK_CLI_CHAT_PROXY_BASE_URL",
        "GROK_CONFIG",
        "GROK_CONFIG_PATH",
        # What a running Grok tells its own hooks.
        "GROK_SESSION_ID",
        "GROK_EVENT",
        "GROK_MESSAGE",
    )

    def original(self, machine: Machine) -> Path:
        return Path(machine.environ.get(HOME) or machine.home / ".grok")

    def environment(self, homes: Homes, machine: Machine) -> dict[str, str]:
        if homes.account is not None:
            return {HOME: str(homes.account)}
        chosen = machine.environ.get(HOME)
        return {HOME: chosen} if chosen else {}

    def prepare(self, homes: Homes, machine: Machine) -> None:
        homes.used.mkdir(parents=True, exist_ok=True, mode=0o700)
        carry_servers(homes)

    def identity(self, call: ToolCall) -> Identity | None:
        """Whether somebody is signed in: signing out clears the file. Who it is stands only inside it, next
        to the tokens, and nothing in there is read."""
        try:
            signed_in = (call.homes.used / SIGN_IN).stat().st_size > 2
        except OSError:
            return None
        return Identity() if signed_in else None
