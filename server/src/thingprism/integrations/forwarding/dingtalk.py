"""A robot in a group of 钉钉 (DingTalk).

Its documentation could not be opened. From reports of others, to be tried with a real robot: the
address, the message, the signature, 20 messages a minute, and the numbers 310000 (key word, signature
or sender not accepted, told apart by the words), 130101 (too often) and 300005 (no such robot).
"""

import base64
import hashlib
import hmac
from typing import Any
from urllib.parse import urlencode

from thingprism.core.db import utcnow

from .base import Notice, Place, Post, Target, number, one_line

_CODES = {130101: "forward_too_often", 300005: "forward_gone"}


class DingTalk(Place):
    id = "dingtalk"
    name = "钉钉"
    hosts = ("oapi.dingtalk.com",)
    has_secret = True

    def post(self, target: Target, notice: Notice) -> Post:
        url = target.address
        if target.secret:
            url += "&" + urlencode(signature(target.secret, str(int(utcnow().timestamp() * 1000))))
        return Post(url, {"msgtype": "text", "text": {"content": one_line(notice)}})

    def refusal(self, status: int, answer: Any) -> str | None:
        code = number(answer, "errcode")
        if not code:
            return None
        if code in _CODES:
            return _CODES[code]
        if code != 310000:
            return "forward_refused"
        words = str(answer.get("errmsg") or "").lower()
        if "sign" in words or "timestamp" in words:
            return "forward_wrong_secret"
        return "forward_wrong_sender" if "ip" in words.split() else "forward_key_word"


def signature(secret: str, timestamp: str) -> dict[str, str]:
    digest = hmac.new(secret.encode(), f"{timestamp}\n{secret}".encode(), hashlib.sha256).digest()
    return {"timestamp": timestamp, "sign": base64.b64encode(digest).decode()}


PLACE = DingTalk()
