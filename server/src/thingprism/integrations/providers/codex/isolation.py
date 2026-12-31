"""One Codex account, one ``CODEX_HOME``.

Codex keeps everything below that directory: the sign-in (``auth.json``), an installation id it
makes for itself on first use, its settings, history and databases. An account's directory holds
the first two for itself and links the rest to the user's original one, so every account sees the
same history. The settings are a copy (``settings.py``): they can name another service, and Codex would
send it the account's sign-in. The databases are the exception: SQLite names its side files after the
path it opens, so a linked database would get a second write-ahead log and break. Codex is told to
open them where they are instead (``CODEX_SQLITE_HOME``).
"""

from pathlib import Path

from ..base import Homes, Identity, Machine, Shared, ToolCall
from ..common.files import fingerprint, masked
from . import settings
from .app_server import AppServer, RpcError
from .errors import failed

HOME = "CODEX_HOME"
SQLITE_HOME = "CODEX_SQLITE_HOME"
INSTALLATION_ID = "installation_id"


class CodexIsolation:
    private = (
        "auth.json",
        "auth.lock",
        INSTALLATION_ID,
        settings.CONFIG,  # shared too, but not by a link: see settings.py
        "models_cache*.json",
        ".credentials.json",
        "mcp-oauth-locks",
        "*.sqlite*",
        "log",
        "tmp",
        ".tmp",
        "cache",
    )
    shared = (
        Shared(name="sessions", group="history"),
        Shared(name="archived_sessions", group="history"),
        # Codex writes one lock per conversation here: two windows on one conversation are kept
        # apart only when all accounts look at the same locks.
        Shared(name="thread-writer-locks", group="history"),
        Shared(name="session_index.jsonl", group="history", kind="file", copy_fallback=False),
        Shared(name="history.jsonl", group="history", kind="file", copy_fallback=False),
        Shared(name="skills", group="skills"),
        Shared(name="plugins", group="skills"),
        Shared(name="prompts", group="skills"),
        Shared(name="rules", group="settings"),
        Shared(name="AGENTS.md", group="settings", kind="file"),
    )
    scrub = (HOME, SQLITE_HOME, "OPENAI_*", "CODEX_API_KEY", "CODEX_ACCESS_TOKEN", "CODEX_INTERNAL_*",
             "CODEX_THREAD_ID", "CODEX_SANDBOX*")  # fmt: skip

    def original(self, machine: Machine) -> Path:
        return Path(machine.environ.get(HOME) or machine.home / ".codex")

    def environment(self, homes: Homes, machine: Machine) -> dict[str, str]:
        if homes.account is None:
            # The user's own choice of directory is part of "where it is".
            return {name: machine.environ[name] for name in (HOME, SQLITE_HOME) if machine.environ.get(name)}
        variables = {HOME: str(homes.account)}
        if "history" in homes.share:
            variables[SQLITE_HOME] = machine.environ.get(SQLITE_HOME) or str(homes.original)
        return variables

    def prepare(self, homes: Homes, machine: Machine) -> None:
        # Codex refuses to start when the directory it is pointed at does not exist.
        homes.used.mkdir(parents=True, exist_ok=True, mode=0o700)
        if homes.account is not None:
            settings.sync(homes)

    def identity(self, call: ToolCall) -> Identity | None:
        with AppServer(call) as server:
            return read_identity(server, call.homes.used)


def read_identity(server: AppServer, home: Path) -> Identity | None:
    """Who is signed in, asked of Codex itself, without renewing the sign-in."""
    try:
        answer = server.request("account/read", {"refreshToken": False})
    except RpcError as exc:
        raise failed(exc) from exc
    account = answer.get("account")
    if not isinstance(account, dict):
        return None
    hint = masked(_installation_id(home))
    if account.get("type") != "chatgpt":
        return Identity(plan="API Key", hint=hint)
    email = account.get("email") or None
    return Identity(
        email=email,
        plan=_plan(account.get("planType")),
        # By address and not by user id: older versions do not report the id, and the comparison
        # must not change its mind when Codex is updated.
        key=fingerprint(email.strip().lower() if email else answer.get("userId")),
        hint=hint,
    )


def _plan(value: object) -> str | None:
    if not isinstance(value, str) or not value or value == "unknown":
        return None
    return value.replace("_", " ").title()


def _installation_id(home: Path) -> str | None:
    """Read for display only. Codex makes it; it is never written, copied or shared."""
    try:
        return (home / INSTALLATION_ID).read_text().strip()[:64]
    except (OSError, UnicodeDecodeError):
        return None
