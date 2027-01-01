"""What a server and a computer say to each other the first time, and the link that begins it.

The page of the server shows a link with a code. The computer names the code by its fingerprint, and the
server answers with a token sealed with a key made from the code: nothing that travels between them is of
use to somebody who only listens, and only the server that made the code can answer. The page itself shows
the code: when that is opened without HTTPS, who listens sees it too, for the ten minutes it is good.
"""

import re
import secrets
import uuid
from dataclasses import dataclass
from urllib.parse import parse_qs, quote, urlsplit

from pydantic import BaseModel, Field

from thingprism.core import channel
from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason
from thingprism.core.trace import register_hints
from thingprism.integrations.web.addresses import AddressRefused, AddressRule

from .protocol import PROTOCOL

ALPHABET = "23456789ABCDEFGHJKMNPQRSTVWXYZ"
"""Without 0 and O, 1, I and L, and U: a code is also read out and typed."""
CODE_LENGTH = 16
"""78 bits, so that no code can be found by trying from what was said over an open connection."""
APP_LINK = "thingprism://join"
PAGE = "/connect"
SYNC = "sync/"
NAME, ANSWER = "pairing-name", "pairing-answer"

register_reasons(
    {
        "join_link_unreadable": (
            "这不是连接电脑的链接，请从服务器的「电脑 → 连接电脑」里整段复制",
            "This link does not connect a computer. Copy all of it from Computers → Connect on the server",
        ),
        "join_needs_https": (
            "{host} 不在你自己的网络里，又没有用 HTTPS，路上的人能看到内容。请给服务器配上 HTTPS",
            "{host} is not in your own network and does not use HTTPS, so others could read along. "
            "Give the server HTTPS",
        ),
        "join_server_unreachable": (
            "连不上 {host}，请看看这台电脑能不能打开那个地址",
            "{host} cannot be reached. Check that this computer can open that address",
        ),
        "join_certificate": (
            "这台电脑不信任 {host} 的证书。自己签的证书要先装到这台电脑上",
            "This computer does not trust the certificate of {host}. One you made yourself has to be "
            "installed here first",
        ),
        "join_no_server": (
            "{host} 上没有能连接的 ThingPrism，它可能还是旧版本",
            "There is no ThingPrism at {host} that can be connected to. It may be an older version",
        ),
        "join_code_gone": (
            "这个连接码过期了、用过了或者不对，请在服务器上重新生成一个",
            "This code has expired, was used, or is wrong. Make a new one on the server",
        ),
        "join_link_for_sync": (
            "这个链接是给「同步」用的，请在「设置 → 同步」里粘贴",
            "This link is for sync. Paste it in Settings → Sync",
        ),
        "join_already": ("这台电脑已经连接着「{name}」", "This computer is connected to “{name}” already"),
    }
)
register_hints(
    {
        "join_link_unreadable": ("重新复制一次整段链接", None),
        "join_code_gone": ("在服务器上重新生成一个，十分钟内有效", None),
        "join_server_unreachable": ("确认两边在同一个网络，或者服务器的地址对外可用", None),
    }
)


class JoinRefused(Exception):
    def __init__(self, why: Reason) -> None:
        super().__init__(why.text)
        self.reason = why


# ------------------------------------------------------------------ the link


@dataclass(frozen=True, slots=True)
class JoinLink:
    server: str
    """``https://thingprism.example.com``, with a path when it lives under one."""
    code: str
    sync: bool = False
    """For keeping one list on several computers (``runner/keeping.py``), and nothing else: the server gets
    nothing to say on this computer."""

    @property
    def page(self) -> str:
        """For copying. What stands behind # is never sent to a server, so it is in no log."""
        return f"{self.server}{PAGE}#{SYNC if self.sync else ''}{written(self.code)}"

    @property
    def app(self) -> str:
        purpose = "&for=sync" if self.sync else ""
        return f"{APP_LINK}?server={quote(self.server, safe='')}&code={self.code}{purpose}"

    @property
    def host(self) -> str:
        return urlsplit(self.server).netloc


def new_code() -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))


def written(code: str) -> str:
    return "-".join(code[i : i + 4] for i in range(0, len(code), 4))


def read_link(text: str) -> JoinLink:
    """Either form of the link. It may come from any web page, so only what is understood is used."""
    text = text.strip()
    server, code, sync = "", "", False
    if text.lower().startswith(APP_LINK):
        query = parse_qs(urlsplit(text).query)
        server, code = query.get("server", [""])[0], query.get("code", [""])[0]
        sync = query.get("for") == ["sync"]
    elif PAGE in text:
        server, _, code = text.rpartition("#")
        server = server.rstrip("/").removesuffix(PAGE)
        sync, code = code.startswith(SYNC), code.removeprefix(SYNC)
    code = re.sub(r"[\s-]", "", code).upper()
    if len(code) != CODE_LENGTH or set(code) - set(ALPHABET):
        raise JoinRefused(reason("join_link_unreadable"))
    return JoinLink(_address(server), code, sync)


def _address(server: str) -> str:
    try:
        parts = urlsplit(server.strip())
        port = parts.port
    except ValueError:
        raise JoinRefused(reason("join_link_unreadable")) from None
    if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.query:
        raise JoinRefused(reason("join_link_unreadable"))
    host = f"[{parts.hostname}]" if ":" in parts.hostname else parts.hostname
    return f"{parts.scheme}://{host}{f':{port}' if port else ''}{parts.path.rstrip('/')}"


def encrypted(server: str) -> bool:
    return server.startswith("https://")


def check_way(server: str, addresses: AddressRule | None = None) -> None:
    """Without HTTPS only within one's own network. Blocks: the name has to be looked up."""
    if encrypted(server):
        return
    parts = urlsplit(server)
    try:
        own = (addresses or AddressRule()).is_own(parts.hostname or "", parts.port or 80)
    except AddressRefused:
        raise JoinRefused(reason("join_server_unreachable", host=parts.netloc)) from None
    if not own:
        raise JoinRefused(reason("join_needs_https", host=parts.netloc))


# ------------------------------------------------------------------ what is said


class Join(BaseModel):
    """``pairing``: the fingerprint of the code."""

    pairing: str = Field(max_length=64)
    protocol: int = PROTOCOL
    version: str = Field(max_length=32)


class JoinAs(Join):
    name: str = Field(min_length=1, max_length=80)
    os: str = Field(max_length=80)


class Sealed(BaseModel):
    """JSON, sealed with the key made from the code."""

    sealed: str


class About(BaseModel):
    """What a person has to know before saying yes."""

    workspace: str
    workspace_id: uuid.UUID
    person: str
    """Whose computer it will be there."""
    person_id: uuid.UUID
    version: str


class Joined(BaseModel):
    device_id: uuid.UUID
    token: str = Field(repr=False)


def name_of(code: str) -> str:
    return channel.fingerprint(code, NAME)


def answer_key(code: str) -> bytes:
    return channel.key_from(code, ANSWER)
