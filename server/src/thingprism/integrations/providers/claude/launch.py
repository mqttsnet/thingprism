"""Starting Claude Code in a terminal, or the desktop app with its own window data."""

import json
from pathlib import Path
from typing import Any

from ..base import LaunchPlan, LaunchRequest, OpenMode, Service, ToolFailed
from ..common.electron import electron_args
from ..common.files import read_json
from ..reasons import reason
from . import models
from .config_switch import ADDRESS, TOKEN
from .profile import SETTINGS, without_other_service

ARGUMENT = "--settings"
LARGEST = 2 * 1024 * 1024
"""Claude Code takes no larger file (https://code.claude.com/docs/en/cli-reference)."""
STATUS_FILE = "tp-status.json"
"""Where the status line leaves what Claude Code reports while it runs (see ``quota.py``)."""


class ClaudeLaunch:
    def plan(self, request: LaunchRequest) -> LaunchPlan:
        if request.mode is OpenMode.DESKTOP:
            return LaunchPlan(args=(*electron_args(request), *request.args))
        resume = ("--resume", request.resume) if request.resume else ()
        if request.service is not None:
            return _with_service(request, request.service, resume)
        env = {}
        if request.api_key:
            env["ANTHROPIC_API_KEY"] = request.api_key
            if request.base_url:
                env["ANTHROPIC_BASE_URL"] = request.base_url
        return LaunchPlan(args=(*self._status_line(request), *resume, *request.args), env=env)

    @staticmethod
    def _status_line(request: LaunchRequest) -> tuple[str, ...]:
        """Have Claude Code write its own usage figures down while it runs, which costs no request.

        Only in an account's own directory, and only when the user has no status line: theirs stays."""
        if request.homes.account is None or request.machine.system == "windows":
            return ()
        settings = _settings(request)
        if "statusLine" in settings or ARGUMENT in request.args:
            return ()
        file = f'"$CLAUDE_CONFIG_DIR/{STATUS_FILE}"'
        command = f'umask 077; cat > {file[:-1]}.part" && mv {file[:-1]}.part" {file}'
        return (ARGUMENT, json.dumps({"statusLine": {"type": "command", "command": command}}))


def _with_service(request: LaunchRequest, service: Service, resume: tuple[str, ...]) -> LaunchPlan:
    """The variables in a file of settings win over those of the window, and a project may bring such a file.
    Then the key would go to the address that stands there. So address and models are said once more as
    settings of this start, which win over every file (https://code.claude.com/docs/en/settings#settings-precedence).
    The key is not: arguments can be read by others.

    There is one such argument, so the user's own becomes part of ours. It goes into a file: it may have been
    one, with something in it that is nobody else's business."""
    args, theirs = _without_settings(request)
    named = _settings(request).get("env")
    env = theirs.get("env", {})
    there = frozenset(request.env) | frozenset(env) | (frozenset(named) if isinstance(named, dict) else set())
    said = {
        ADDRESS: service.base_url,
        **models.variables(service.model or None, service.small_model or None, there),
    }
    text = json.dumps(theirs | {"env": env | said}, ensure_ascii=False)
    own = request.own_file if theirs else None
    return LaunchPlan(
        args=(ARGUMENT, str(own) if own is not None else text, *resume, *args),
        env={**said, TOKEN: service.api_key},
        own_file=text if own is not None else None,
    )


def _without_settings(request: LaunchRequest) -> tuple[tuple[str, ...], dict[str, Any]]:
    """What the user typed without their settings, and these. Where there are several the last one counts, as
    for Claude Code. What cannot be read stops the start: without it the window is not what they wanted, and
    with it nobody knows where the key goes."""
    rest: list[str] = []
    given: str | None = None
    words = iter(request.args)
    for word in words:
        name, sign, value = word.partition("=")
        if word == "--":  # everything after it is what they say to Claude
            rest += [word, *words]
        elif name != ARGUMENT:
            rest.append(word)
        else:
            given = value if sign else next(words, "")
    return tuple(rest), _read(given, request.working_dir) if given is not None else {}


def _read(given: str, folder: Path) -> dict[str, Any]:
    """Settings as they are typed, or the file with them. Another service's address, key and models are left
    out, as they are of the user's usual settings in such a window."""
    try:
        text: str | bytes = given
        if not given.lstrip().startswith("{"):
            path = folder / given
            if not path.is_file() or path.stat().st_size > LARGEST:
                raise ValueError
            text = path.read_bytes()
        found = json.loads(text)
        if not isinstance(found, dict) or not isinstance(found.get("env", {}), dict):
            raise ValueError
    except (OSError, ValueError, RecursionError):
        raise ToolFailed(reason("args_settings_unreadable", argument=ARGUMENT)) from None
    return without_other_service(found)


def _settings(request: LaunchRequest) -> dict[str, Any]:
    found = read_json(request.homes.used / SETTINGS)
    return found if isinstance(found, dict) else {}
