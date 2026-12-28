"""Signing in with ``grok login --device-auth``: it prints an address and a code, and waits until the page was
agreed to. An API key is tried once and kept by us, never written into Grok's files.

How the two lines look is not documented. So the code is looked for in both ways a sign-in with a code has: in
a line, and as a part of the address.
"""

import re
from collections.abc import Mapping, Sequence
from urllib.parse import urlsplit

from thingprism.core.schemas import Reason

from ..base import LoginMethod, SignInRequest, SignInRun, within
from ..common.key_check import KeySignIn
from ..common.official_sign_in import CommandSignIn, Script
from ..reasons import reason
from .isolation import GrokIsolation

CODE = re.compile(r"(?:user_code=|(?<![\w/=.-]))([A-Z0-9]{4,5}-[A-Z0-9]{4,5})(?![\w-])")
SITES = ("x.ai", "grok.com")
MODELS = "https://api.x.ai/v1/models"


class GrokSignIn:
    exclusive = ""

    def start(self, request: SignInRequest) -> SignInRun:
        if request.method is LoginMethod.API_KEY:
            return KeySignIn(request, MODELS, _key_headers, "xAI")
        script = Script(
            args=("login", "--device-auth"), is_link=_is_sign_in_page, user_code=CODE, failure=_printed
        )
        return CommandSignIn(request, script, GrokIsolation().identity, open_link=False)


def _key_headers(key: str) -> Mapping[str, str]:
    return {"Authorization": f"Bearer {key}"}


def _is_sign_in_page(address: str) -> bool:
    parts = urlsplit(address)
    host = parts.hostname or ""
    return parts.scheme == "https" and within(host, SITES) and not host.startswith("docs.")


def _printed(lines: Sequence[str]) -> Reason | None:
    text = " ".join(lines).lower()
    if "denied" in text or "declined" in text:
        return reason("sign_in_declined")
    if "expired" in text or "timed out" in text:
        return reason("sign_in_timeout")
    if "unexpected argument" in text or "unrecognized subcommand" in text:
        return reason("tool_too_old", tool="Grok Build")
    if "error sending request" in text or "dns error" in text or "connection refused" in text:
        return reason("vendor_unreachable", vendor="xAI")
    return None
