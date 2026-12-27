"""What every place that notifications can be forwarded to has in common."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from thingprism.core.reasons import register_reasons

register_reasons(
    {
        "forward_bad_address": ("这个地址不完整，请从对方那里重新复制", "This address is incomplete"),
        "forward_wrong_place": ("这不是{service}的地址", "This is not an address of {service}"),
        "forward_not_secure": ("公网上的地址要以 https 开头", "A public address must begin with https"),
        "forward_unreachable": ("连不上这个地址", "This address cannot be reached"),
        "forward_gone": ("对方不认识这个地址，机器人可能已经删除", "The address is not known there any more"),
        "forward_key_word": (
            "对方要求消息里有指定的关键词，请在机器人里把「ThingPrism」加为关键词",
            "The robot wants a key word in every message: add “ThingPrism” to its key words",
        ),
        "forward_wrong_secret": ("签名密钥不对", "The signing secret is wrong"),
        "forward_wrong_sender": (
            "对方只接受指定的 IP，请把这台服务器加进去",
            "Only certain IP addresses may send there: add this server",
        ),
        "forward_too_often": ("发得太频繁，对方暂时不收", "Too many messages, they are refused for a while"),
        "forward_refused": ("对方没有收下这条通知（{status}）", "The notification was refused ({status})"),
    }
)


class ForwardFailed(Exception):
    """``code`` is a registered reason. The text of the answer is not kept: it may quote the address."""

    def __init__(self, code: str, **params: str | int) -> None:
        super().__init__(code)
        self.code = code
        self.params = params

    @property
    def passes(self) -> bool:
        """Whether trying again later can help."""
        return self.code in ("forward_unreachable", "forward_too_often")


@dataclass(frozen=True, slots=True)
class Notice:
    """All that ever leaves: the title of a notification. Not its details, not where this installation
    is, never a word of a conversation."""

    title: str
    kind: str
    at: datetime


@dataclass(frozen=True, slots=True)
class Target:
    address: str = field(repr=False)
    """Usually holds the key of the place."""
    secret: str = field(default="", repr=False)


@dataclass(frozen=True, slots=True)
class Post:
    url: str = field(repr=False)
    body: dict[str, Any]
    headers: Mapping[str, str] = field(default_factory=dict, repr=False)


class Place:
    """One service. Its file overrides what is different there."""

    id: str = ""
    name: str = ""
    hosts: tuple[str, ...] = ()
    """Where it lives; empty: people run it themselves, so any host is right."""
    has_secret: bool = False
    """It can be asked to accept only signed messages, or needs a token."""

    def post(self, target: Target, notice: Notice) -> Post:
        raise NotImplementedError

    def refusal(self, status: int, answer: Any) -> str | None:
        """The reason inside an answer. ``None``: it says nothing special, and the status decides."""
        return None


def check(place: Place, status: int, raw: bytes) -> None:
    """Raises ``ForwardFailed`` when the place did not take it."""
    try:
        answer = json.loads(raw)
    except ValueError:
        answer = None
    if (code := place.refusal(status, answer)) is not None:
        raise ForwardFailed(code, **({"status": status} if code == "forward_refused" else {}))
    if status in (404, 410):
        raise ForwardFailed("forward_gone")
    if status == 429:
        raise ForwardFailed("forward_too_often")
    if status in (401, 403):
        raise ForwardFailed("forward_wrong_secret" if place.has_secret else "forward_gone")
    if not 200 <= status < 300:
        raise ForwardFailed("forward_refused", status=status)


def number(answer: Any, name: str) -> int | None:
    value = answer.get(name) if isinstance(answer, dict) else None
    return value if isinstance(value, int) and not isinstance(value, bool) else None


_NO_TAGS = str.maketrans({"<": "＜", ">": "＞", "\r": " ", "\n": " "})


def one_line(notice: Notice) -> str:
    """For places with nothing but text. The product's name comes first: people see whose it is, and
    robots that ask for a key word find one. A title may hold the name somebody gave to a window, and in
    these places a tag calls people, or a whole group: its brackets become others that only look so."""
    return f"ThingPrism：{notice.title}".translate(_NO_TAGS)
