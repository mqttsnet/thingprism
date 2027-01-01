"""Starting Claude Code in a terminal, or the desktop app with its own window data."""

import json
from typing import Any

from ..base import LaunchPlan, LaunchRequest, OpenMode, Service
from ..common.electron import electron_args
from ..common.files import read_json
from . import models
from .config_switch import ADDRESS, TOKEN
from .profile import SETTINGS

STATUS_FILE = "tp-status.json"
"""Where the status line leaves what Claude Code reports while it runs (see ``quota.py``)."""


class ClaudeLaunch:
    def plan(self, request: LaunchRequest) -> LaunchPlan:
        if request.mode is OpenMode.DESKTOP:
            return LaunchPlan(args=(*electron_args(request), *request.args))
        resume = ("--resume", request.resume) if request.resume else ()
        if request.service is not None:
            own, env = _with_service(request, request.service)
            return LaunchPlan(args=(*own, *resume, *request.args), env=env)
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
        if "statusLine" in settings or "--settings" in request.args:
            return ()
        file = f'"$CLAUDE_CONFIG_DIR/{STATUS_FILE}"'
        command = f'umask 077; cat > {file[:-1]}.part" && mv {file[:-1]}.part" {file}'
        return ("--settings", json.dumps({"statusLine": {"type": "command", "command": command}}))


def _with_service(request: LaunchRequest, service: Service) -> tuple[tuple[str, ...], dict[str, str]]:
    """The variables in a file of settings win over those of the window, and a project may bring such a file.
    Then the key would go to the address that stands there. So address and models are said once more as
    settings of this start, which win over every file. The key is not: arguments can be read by others."""
    named = _settings(request).get("env")
    there = frozenset(request.env) | (frozenset(named) if isinstance(named, dict) else frozenset())
    said = {
        ADDRESS: service.base_url,
        **models.variables(service.model or None, service.small_model or None, there),
    }
    mine = any(word.partition("=")[0] == "--settings" for word in request.args)
    return () if mine else ("--settings", json.dumps({"env": said})), {**said, TOKEN: service.api_key}


def _settings(request: LaunchRequest) -> dict[str, Any]:
    found = read_json(request.homes.used / SETTINGS)
    return found if isinstance(found, dict) else {}
