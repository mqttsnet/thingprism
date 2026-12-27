"""Starting Claude Code in a terminal, or the desktop app with its own window data."""

import json

from ..base import LaunchPlan, LaunchRequest, OpenMode
from ..common.electron import electron_args
from ..common.files import read_json
from .profile import SETTINGS

STATUS_FILE = "tp-status.json"
"""Where the status line leaves what Claude Code reports while it runs (see ``quota.py``)."""


class ClaudeLaunch:
    def plan(self, request: LaunchRequest) -> LaunchPlan:
        if request.mode is OpenMode.DESKTOP:
            return LaunchPlan(args=(*electron_args(request), *request.args))
        resume = ("--resume", request.resume) if request.resume else ()
        env: dict[str, str] = {}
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
        settings = read_json(request.homes.account / SETTINGS)
        if (isinstance(settings, dict) and "statusLine" in settings) or "--settings" in request.args:
            return ()
        file = f'"$CLAUDE_CONFIG_DIR/{STATUS_FILE}"'
        command = f'umask 077; cat > {file[:-1]}.part" && mv {file[:-1]}.part" {file}'
        return ("--settings", json.dumps({"statusLine": {"type": "command", "command": command}}))
