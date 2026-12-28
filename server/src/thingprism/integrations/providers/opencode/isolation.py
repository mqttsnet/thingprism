"""One set of sign-ins, one ``XDG_DATA_HOME``.

Moving only the database (``OPENCODE_DB``) would not do: a new database takes over the sign-ins an older
version left in the usual folder, so a new account would begin with the user's own. The price is that
programs OpenCode starts see the variable as well, and some of them keep their own things there.

Settings, skills and MCP servers are in ``~/.config/opencode``, which is not moved: all accounts use the
same ones without any link.
"""

from pathlib import Path

from ..base import Homes, Identity, Machine, Shared, ToolCall

DATA = "XDG_DATA_HOME"


class OpenCodeIsolation:
    private: tuple[str, ...] = ("*",)
    """Everything in there is in one database, with the sign-ins."""
    shared: tuple[Shared, ...] = ()
    scrub = (
        DATA,
        "OPENCODE_DB",
        "OPENCODE_AUTH_CONTENT",
        "OPENCODE_CONFIG_CONTENT",
        "OPENCODE_API_KEY",
        "OPENCODE_PASSWORD",
        "OPENCODE_SERVER_PASSWORD",
    )

    def original(self, machine: Machine) -> Path:
        return Path(machine.environ.get(DATA) or machine.home / ".local" / "share") / "opencode"

    def environment(self, homes: Homes, machine: Machine) -> dict[str, str]:
        if homes.account is not None:
            return {DATA: str(homes.account)}
        # Its own sign-in is where the user's settings say it is.
        kept = {name: machine.environ.get(name) for name in (DATA, "OPENCODE_DB")}
        return {name: value for name, value in kept.items() if value}

    def prepare(self, homes: Homes, machine: Machine) -> None:
        homes.used.mkdir(parents=True, exist_ok=True, mode=0o700)

    def identity(self, call: ToolCall) -> Identity | None:
        return None  # nobody but its user can tell, see ``tells_identity``
