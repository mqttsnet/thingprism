"""One Claude account, one ``CLAUDE_CONFIG_DIR``.

On macOS the sign-in is in the keychain, under a name made from the exact text of that directory's
path. So the path is always handed over exactly as it was stored: spelled another way (a resolved
link, other capitals) it would be another, signed-out account. ``HOME`` is never changed either,
the keychain would not be found.
"""

import json
from pathlib import Path
from typing import Any

from ..base import Homes, Identity, Machine, Shared, ToolCall, ToolFailed
from ..common.files import fingerprint, masked, read_json
from ..common.run import run
from ..reasons import reason
from .profile import CONFIG_DIR, OTHER_SERVICE, profile_of, sync


class ClaudeIsolation:
    private = (
        ".credentials.json",
        ".claude.json*",
        "settings.json",  # shared too, but not by a link alone: see profile.py
        "sessions",
        "ide",
        "statsig",
        "cache",
        "debug",
        "shell-snapshots",
        "session-env",
        "backups",
        "telemetry",
    )
    shared = (
        Shared(name="projects", group="history"),
        Shared(name="file-history", group="history"),
        Shared(name="todos", group="history"),
        Shared(name="plans", group="history"),
        Shared(name="history.jsonl", group="history", kind="file", copy_fallback=False),
        Shared(name="skills", group="skills"),
        Shared(name="commands", group="skills"),
        Shared(name="agents", group="skills"),
        Shared(name="plugins", group="skills"),
        Shared(name="output-styles", group="settings"),
        Shared(name="rules", group="settings"),
        Shared(name="CLAUDE.md", group="settings", kind="file"),
        Shared(name="keybindings.json", group="settings", kind="file"),
    )
    scrub = (*OTHER_SERVICE, "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SSE_PORT",
             "CLAUDE_CODE_SESSION*", "CLAUDE_CODE_CHILD_SESSION")  # fmt: skip

    def original(self, machine: Machine) -> Path:
        return Path(machine.environ.get(CONFIG_DIR) or machine.home / ".claude")

    def environment(self, homes: Homes, machine: Machine) -> dict[str, str]:
        if homes.account is not None:
            return {CONFIG_DIR: str(homes.account)}
        # Set only when the user set it: with it, even to the usual directory, the keychain entry
        # has another name and Claude Code would look signed out.
        chosen = machine.environ.get(CONFIG_DIR)
        return {CONFIG_DIR: chosen} if chosen else {}

    def prepare(self, homes: Homes, machine: Machine) -> None:
        homes.used.mkdir(parents=True, exist_ok=True, mode=0o700)
        sync(homes, machine)

    def identity(self, call: ToolCall) -> Identity | None:
        status = _status(call)
        profile = read_json(profile_of(call.homes, call.machine))
        profile = profile if isinstance(profile, dict) else {}
        return identify(status, profile)


def _status(call: ToolCall) -> dict[str, Any] | None:
    """``claude auth status --json``. None: this version does not have it."""
    done = run(call, ["auth", "status", "--json"])
    start, end = done.out.find("{"), done.out.rfind("}")
    if start < 0 or end < start:
        if "unknown command" in done.err.lower() or "unknown option" in done.err.lower():
            return None
        raise ToolFailed(reason("tool_answer", tool="Claude Code"))
    try:
        value = json.loads(done.out[start : end + 1])
    except ValueError:
        raise ToolFailed(reason("tool_answer", tool="Claude Code")) from None
    return value if isinstance(value, dict) else None


def identify(status: dict[str, Any] | None, profile: dict[str, Any]) -> Identity | None:
    """Who is signed in. The status says whether anybody is, the profile file who exactly."""
    account = profile.get("oauthAccount")
    account = account if isinstance(account, dict) else {}
    if status is not None and status.get("loggedIn") is False:
        return None
    if status is None and not account:
        return None
    status = status or {}
    email = _text(status.get("email")) or _text(account.get("emailAddress"))
    plan = _text(account.get("planDisplayName")) or _text(status.get("subscriptionType"))
    if plan and plan.islower():
        plan = plan.replace("_", " ").title()
    user = _text(account.get("accountUuid"))
    # One person in two organisations is two accounts with two quotas.
    key = fingerprint(user, _text(account.get("organizationUuid")) or "") if user else fingerprint(
        email.lower() if email else None
    )  # fmt: skip
    return Identity(
        email=email,
        plan=plan,
        key=key,
        hint=masked(_text(profile.get("machineID")) or _text(profile.get("userID"))),
    )


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None
