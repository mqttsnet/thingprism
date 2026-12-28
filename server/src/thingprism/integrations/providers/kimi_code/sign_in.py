"""Signing in with ``kimi login``: it prints an address and a code, and waits until the page was agreed to.

How the two lines look is not documented, only that they are the ones of RFC 8628. So the code is looked
for in both ways that has: in a line, and as a part of the address.
"""

import re
from collections.abc import Sequence
from urllib.parse import urlsplit

from thingprism.core.schemas import Reason

from ..base import SignInRequest, SignInRun, within
from ..common.official_sign_in import CommandSignIn, Script
from ..reasons import reason
from .isolation import KimiIsolation

CODE = re.compile(r"(?:user_code=|(?<![\w/=.-]))([A-Z0-9]{4}-[A-Z0-9]{4})(?![\w-])")
SITES = ("kimi.com", "kimi.ai")


class KimiSignIn:
    exclusive = ""

    def start(self, request: SignInRequest) -> SignInRun:
        script = Script(args=("login",), is_link=_is_sign_in_page, user_code=CODE, failure=_printed)
        return CommandSignIn(request, script, KimiIsolation().identity, open_link=False)


def _is_sign_in_page(address: str) -> bool:
    parts = urlsplit(address)
    return parts.scheme == "https" and within(parts.hostname or "", SITES)


def _printed(lines: Sequence[str]) -> Reason | None:
    text = " ".join(lines).lower()
    if "access_denied" in text or "denied" in text:
        return reason("sign_in_declined")
    if "expired" in text:
        return reason("sign_in_timeout")
    if "unknown command" in text or "no such command" in text:
        return reason("tool_too_old", tool="Kimi Code")
    if any(sign in text for sign in ("enotfound", "econnrefused", "etimedout", "fetch failed")):
        return reason("vendor_unreachable", vendor="Kimi")
    return None
