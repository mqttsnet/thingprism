"""Signing in to Claude Code with ``claude auth login``.

The command knows two links. The one it opens in the browser comes back to a port on this computer
by itself: right for signing in here. The one it prints leads to a page that shows a code: right
for signing in anywhere else. On macOS and Linux ``BROWSER`` points at a tiny script that writes
the first link down instead of opening it, so that ThingPrism opens the browser, or nobody does.
On Windows the command opens the browser itself unless ``BROWSER`` names a missing program.

Adapted from CC Switch (MIT, farion1231/cc-switch, ``services/claude_account/login.rs``).
"""

import shutil
import sys
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

from thingprism.core.schemas import Reason

from ..base import LoginMethod, SignInProgress, SignInRequest, SignInRun
from ..common.key_check import KeySignIn
from ..common.official_sign_in import CommandSignIn, Script
from ..reasons import reason
from .isolation import ClaudeIsolation

OPENER = """#!/bin/sh
printf '%s' "$1" > "$TP_OPENED_LINK.part" && mv "$TP_OPENED_LINK.part" "$TP_OPENED_LINK"
exit 0
"""
OPENED = "TP_OPENED_LINK"
WINDOWS = sys.platform == "win32"


class ClaudeSignIn:
    exclusive = ""

    def start(self, request: SignInRequest) -> SignInRun:
        if request.method is LoginMethod.API_KEY:
            return KeySignIn(request, "https://api.anthropic.com/v1/models", _key_headers, "Anthropic")
        return LinkSignIn(request)


def _key_headers(key: str) -> Mapping[str, str]:
    return {"x-api-key": key, "anthropic-version": "2023-06-01"}


class LinkSignIn:
    """``claude auth login`` with its browser opener replaced for the time of the sign-in."""

    SETTLE_SECONDS = 3.0

    def __init__(self, request: SignInRequest) -> None:
        self._folder = Path(tempfile.mkdtemp(prefix="tp-sign-in-"))
        self._link = self._folder / "link"
        self._seen = False
        here = request.method is LoginMethod.BROWSER and not WINDOWS
        env = dict(request.call.env)
        env.pop("BROWSER", None)
        if not WINDOWS:
            opener = self._folder / "open.sh"
            opener.write_text(OPENER)
            opener.chmod(0o700)
            env |= {"BROWSER": str(opener), OPENED: str(self._link)}
        elif request.method is LoginMethod.LINK:
            # A program that does not exist: the command then only prints its link.
            env["BROWSER"] = str(self._folder / "none.exe")
        self._run = CommandSignIn(
            replace(request, call=replace(request.call, env=env)),
            Script(
                args=("auth", "login", "--claudeai"),
                is_link=_is_sign_in_page,
                takes_code=_is_code,
                failure=_printed,
                settle_seconds=self.SETTLE_SECONDS if here else 0.0,
            ),
            ClaudeIsolation().identity,
            open_link=here,
            poll=self._look if here else None,
        )

    def _look(self, run: CommandSignIn) -> None:
        if self._seen:
            return
        try:
            link = self._link.read_text().strip()
        except (OSError, UnicodeDecodeError):
            return
        self._seen = True
        if _is_sign_in_page(link):
            run.found_link(link)

    @property
    def output(self) -> list[str]:
        return self._run.output

    def run(self) -> SignInProgress:
        try:
            return self._run.run()
        finally:
            shutil.rmtree(self._folder, ignore_errors=True)

    def paste(self, text: str) -> Reason | None:
        return self._run.paste(text)

    def cancel(self) -> None:
        self._run.cancel()


def _is_sign_in_page(address: str) -> bool:
    parts = urlsplit(address)
    host = parts.hostname or ""
    ours = host in ("claude.ai", "claude.com") or host.endswith((".claude.com", ".claude.ai"))
    return parts.scheme == "https" and ours and parts.path.endswith("/oauth/authorize")


def _is_code(text: str) -> bool:
    """The page shows ``code#state``, without spaces."""
    code, mark, state = text.partition("#")
    return bool(code and mark and state) and not any(c.isspace() for c in text)


def _printed(lines: Sequence[str]) -> Reason | None:
    text = " ".join(lines).lower()
    if "invalid code" in text or "invalid_grant" in text or "400" in text:
        return reason("paste_code_refused")
    if "enotfound" in text or "econnrefused" in text or "etimedout" in text or "fetch failed" in text:
        return reason("vendor_unreachable", vendor="Anthropic")
    if "unknown command" in text or "unknown option" in text:
        return reason("tool_too_old", tool="Claude Code")
    return None
