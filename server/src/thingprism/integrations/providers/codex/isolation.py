"""One Codex account, one ``CODEX_HOME``.

Codex keeps everything below that directory: the sign-in (``auth.json``), an installation id it
makes for itself on first use, its settings, history and databases. An account's directory holds
the first two for itself and links the rest to the user's original one, so every account sees the
same history. The settings are a copy (``settings.py``): they can name another service, and Codex would
send it the account's sign-in. The databases are the exception: SQLite names its side files after the
path it opens, so a linked database would get a second write-ahead log and break. Codex is told to
open them where they are instead (``CODEX_SQLITE_HOME``).
"""

import contextlib
from pathlib import Path
from typing import Any

from ..base import Homes, Identity, Machine, Shared, ToolCall, ToolFailed
from ..common import who
from ..common.files import fingerprint, masked
from . import settings
from .app_server import AppServer, RpcError
from .errors import failed

HOME = "CODEX_HOME"
SQLITE_HOME = "CODEX_SQLITE_HOME"
INSTALLATION_ID = "installation_id"
NAMES_SECONDS = 8.0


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


def read_identity(server: AppServer, home: Path, *, names: bool = False) -> Identity | None:
    """Who is signed in, asked of Codex itself, without renewing the sign-in. ``names``: ask OpenAI what the
    workspace is called as well, which takes a request; else only this computer is asked."""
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
    workspace, called = read_workspace(server, names=names)
    # By address and not by user id: older versions do not report the id, and the comparison
    # must not change its mind when Codex is updated.
    person = fingerprint(email.strip().lower() if email else answer.get("userId"))
    return Identity(
        email=email,
        plan=_plan(account.get("planType")),
        key=who.with_workspace(person, workspace),
        workspace=called,
        hint=hint,
    )


def read_workspace(server: AppServer, *, names: bool = False) -> tuple[str | None, str | None]:
    """Which workspace the sign-in is for, as the second part of a key, and its name. One person may have a
    plan of their own and a seat in a company, with a quota each. Codex tells it since 0.168; an older one, or
    one that has given this up again, leaves it unknown, which is no mistake."""
    answer: dict[str, Any] = {}
    for params in ({"refreshWorkspaceMetadata": True}, {}) if names else ({},):
        with contextlib.suppress(RpcError, ToolFailed):
            answer = server.request("accountSession/list", params, timeout=NAMES_SECONDS)
            break
    sessions = [s for s in answer.get("sessions") or [] if isinstance(s, dict)]
    active = next((s for s in sessions if s.get("isActive")), {})
    chosen = active.get("selectedWorkspaceAccountId")
    if not isinstance(chosen, str) or not chosen:
        return None, None
    known = [
        w for w in active.get("workspaces") or [] if isinstance(w, dict) and w.get("accountId") == chosen
    ]
    called = next((w.get("name") for w in known if w.get("kind") != "personal"), None)
    return who.workspace_of(chosen), called.strip()[:120] or None if isinstance(called, str) else None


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
