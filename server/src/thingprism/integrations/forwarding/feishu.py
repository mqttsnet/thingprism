"""A robot in a group of 飞书 (Feishu, and Lark outside of China).

Read in its documentation (December 2026): the address, the message, the signature and the numbers. The
host of Lark is not on that page.
"""

import base64
import hashlib
import hmac
from typing import Any

from thingprism.core.db import utcnow

from .base import Notice, Place, Post, Target, number, one_line

_CODES = {
    19021: "forward_wrong_secret",
    19022: "forward_wrong_sender",
    19024: "forward_key_word",
    11232: "forward_too_often",
}


class Feishu(Place):
    id = "feishu"
    name = "飞书"
    hosts = ("open.feishu.cn", "open.larksuite.com")
    has_secret = True

    def post(self, target: Target, notice: Notice) -> Post:
        body: dict[str, Any] = {"msg_type": "text", "content": {"text": one_line(notice)}}
        if target.secret:
            body = signature(target.secret, str(int(utcnow().timestamp()))) | body
        return Post(target.address, body)

    def refusal(self, status: int, answer: Any) -> str | None:
        code = number(answer, "code")
        return _CODES.get(code, "forward_refused") if code else None


def signature(secret: str, timestamp: str) -> dict[str, str]:
    """The secret is part of the key, and what is signed is empty: unusual, but so it is documented."""
    digest = hmac.new(f"{timestamp}\n{secret}".encode(), b"", hashlib.sha256).digest()
    return {"timestamp": timestamp, "sign": base64.b64encode(digest).decode()}


PLACE = Feishu()
