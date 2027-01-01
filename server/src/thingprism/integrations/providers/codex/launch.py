"""Starting Codex: the command line tool in a terminal, or the desktop app with its own window data."""

import json

from ..base import LaunchPlan, LaunchRequest, OpenMode, Service
from ..common.electron import electron_args
from .app_server import FILE_STORE
from .config_switch import OURS

BY_ITSELF = "--no-daemon"
"""Windows of Codex share a program in the background that keeps the proxy and the environment of whoever
started it first. A window of ours has its own, so it does its work itself."""
SINCE = (0, 156)
"""Older ones have no such program and refuse the argument."""
KEY = "THINGPRISM_API_KEY"
"""The variable that has the key of a window with another service."""


class CodexLaunch:
    def plan(self, request: LaunchRequest) -> LaunchPlan:
        if request.mode is OpenMode.DESKTOP:
            return LaunchPlan(args=(*electron_args(request), *request.args))
        store = FILE_STORE if request.homes.account is not None else ()
        resume = ("resume", request.resume) if request.resume else ()
        service = request.service
        return LaunchPlan(
            args=(*store, *_at(service), *_by_itself(request), *resume, *request.args),
            env={KEY: service.api_key} if service is not None else {},
        )


def _at(service: Service | None) -> tuple[str, ...]:
    """Settings of this start, which win over every file (https://developers.openai.com/codex/config-basic),
    and a project may not name a provider or its address at all (``config-advanced``). They name the variable
    and not the key: arguments can be read by others. That this service asks for an OpenAI sign-in is never
    said, and nobody is signed in there either."""
    if service is None:
        return ()
    entry = f"model_providers.{OURS}"
    said = {
        "model_provider": OURS,
        f"{entry}.name": "ThingPrism",
        f"{entry}.base_url": service.base_url,
        f"{entry}.wire_api": "responses",
        f"{entry}.env_key": KEY,
        **({"model": service.model} if service.model else {}),
    }
    return tuple(word for name, value in said.items() for word in ("-c", f"{name}={json.dumps(value)}"))


def _by_itself(request: LaunchRequest) -> tuple[str, ...]:
    """Not twice, and not for a window that is to work on another computer: Codex refuses both."""
    typed = {word.partition("=")[0] for word in request.args}
    if typed & {BY_ITSELF, "--remote"} or request.version() < SINCE:
        return ()
    return (BY_ITSELF,)
