"""A robot in a group of 企业微信 (WeCom).

Its documentation could not be opened. From reports of others, to be tried with a real robot: the
address, the message, 20 messages a minute, and the numbers 45009 (too often) and 93000 (no such robot).
"""

from typing import Any

from .base import Notice, Place, Post, Target, number, one_line

_CODES = {45009: "forward_too_often", 93000: "forward_gone"}


class WeCom(Place):
    id = "wecom"
    name = "企业微信"
    hosts = ("qyapi.weixin.qq.com",)

    def post(self, target: Target, notice: Notice) -> Post:
        return Post(target.address, {"msgtype": "text", "text": {"content": one_line(notice)}})

    def refusal(self, status: int, answer: Any) -> str | None:
        code = number(answer, "errcode")
        return _CODES.get(code, "forward_refused") if code else None


PLACE = WeCom()
