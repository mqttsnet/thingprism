"""Starting Codex: the command line tool in a terminal, or the desktop app with its own window data."""

from ..base import LaunchPlan, LaunchRequest, OpenMode
from ..common.electron import electron_args
from .app_server import FILE_STORE

BY_ITSELF = "--no-daemon"
"""Windows of Codex share a program in the background that keeps the proxy and the environment of whoever
started it first. A window of ours has its own, so it does its work itself."""
SINCE = (0, 156)
"""Older ones have no such program and refuse the argument."""


class CodexLaunch:
    def plan(self, request: LaunchRequest) -> LaunchPlan:
        if request.mode is OpenMode.DESKTOP:
            return LaunchPlan(args=(*electron_args(request), *request.args))
        store = FILE_STORE if request.homes.account is not None else ()
        resume = ("resume", request.resume) if request.resume else ()
        return LaunchPlan(args=(*store, *_by_itself(request), *resume, *request.args))


def _by_itself(request: LaunchRequest) -> tuple[str, ...]:
    """Not twice, and not for a window that is to work on another computer: Codex refuses both."""
    typed = {word.partition("=")[0] for word in request.args}
    if typed & {BY_ITSELF, "--remote"} or request.version() < SINCE:
        return ()
    return (BY_ITSELF,)
