"""Starting Codex: the command line tool in a terminal, or the desktop app with its own window data."""

from ..base import LaunchPlan, LaunchRequest, OpenMode
from ..common.electron import electron_args
from .app_server import FILE_STORE


class CodexLaunch:
    def plan(self, request: LaunchRequest) -> LaunchPlan:
        if request.mode is OpenMode.DESKTOP:
            return LaunchPlan(args=(*electron_args(request), *request.args))
        store = FILE_STORE if request.homes.account is not None else ()
        resume = ("resume", request.resume) if request.resume else ()
        return LaunchPlan(args=(*store, *resume, *request.args))
