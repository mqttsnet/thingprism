"""What every official-API connector shares: tokens, posts, receipts, errors and the HTTP helper.

Connectors keep nothing. Tokens come in as a ``Credential`` and go out as a ``Grant`` or ``Tokens``;
the channels module seals and stores them. Every request goes to the platform's fixed official
hosts (``hosts``); tests point a platform at a stand-in with one base URL per platform.
"""

import base64
import hashlib
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import IO, Any, ClassVar
from urllib.parse import urlencode

import httpx2

TIMEOUT = httpx2.Timeout(connect=10.0, read=60.0, write=120.0, pool=10.0)


class OfficialError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotReady(OfficialError):
    """Something is missing on our side (a public address, a chosen board); nothing was sent."""


class AuthExpired(OfficialError):
    """The platform no longer accepts the account's authorization; connect it again."""


class Rejected(OfficialError):
    """The platform refused the request. Nothing was published."""


class Unavailable(OfficialError):
    """The platform could not be reached, or failed, before anything was published. Safe to retry."""


class Unknown(OfficialError):
    """The publishing request may have gone through: someone has to look on the platform."""


class Failed(OfficialError):
    """The platform took the post and then reported that publishing it failed."""


class NotConnected(OfficialError):
    """ThingPrism does not read this platform's post metrics (yet). Nothing was requested."""


METRICS = ("views", "likes", "comments", "shares", "saves")
"""Post metrics, in the order pages show them: views or plays, likes, comments, shares, saves."""

Counts = dict[str, int | None]
"""One post's metrics by name (``METRICS``). ``None``: the platform does not give that one."""


def count(value: Any) -> int | None:
    """A count as platforms send it (a number, or a string of digits for YouTube); ``None`` when absent."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


@dataclass(frozen=True, slots=True)
class App:
    """The developer app a workspace registered on the platform."""

    client_id: str
    client_secret: str


@dataclass(slots=True)
class Tokens:
    access: str
    refresh: str | None = None
    expires_at: datetime | None = None


def expires_in(seconds: Any) -> datetime | None:
    try:
        value = int(seconds)
    except (TypeError, ValueError):
        return None
    return datetime.now(UTC) + timedelta(seconds=value) if value > 0 else None


@dataclass(frozen=True, slots=True)
class Target:
    """Where a post goes when one authorization covers several places (Facebook Pages, boards)."""

    id: str
    name: str


@dataclass(slots=True)
class Grant:
    """What connecting an account gives back."""

    tokens: Tokens
    uid: str
    name: str
    """The handle or display name to show next to the account."""
    targets: list[Target] = field(default_factory=list)
    secrets: dict[str, str] = field(default_factory=dict)
    """Further tokens, e.g. one per Facebook Page. Sealed with the account's tokens."""
    extra: dict[str, str] = field(default_factory=dict)
    """Non-secret facts the connector needs later (a username for links)."""


@dataclass(slots=True)
class Credential:
    tokens: Tokens
    uid: str
    name: str
    target: str | None = None
    secrets: dict[str, str] = field(default_factory=dict)
    extra: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Media:
    name: str
    media_type: str
    size: int
    open: Callable[[], IO[bytes]]
    url: str | None = None
    """A link the platform can download the file from, when the site has a public address."""

    def read(self) -> bytes:
        with self.open() as f:
            return f.read()


@dataclass(frozen=True, slots=True)
class Post:
    format: str
    title: str
    text: str
    tags: list[str]
    images: list[Media]
    video: Media | None = None
    cover: Media | None = None
    options: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Receipt:
    post_id: str
    url: str | None


Submitting = Callable[[], None]
"""Called right before the request that publishes. After it, a failure means "unknown"."""


def pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    return verifier, challenge


def body(post: Post, *, title: bool, hashtags: bool = True) -> str:
    """The text as most platforms take it: the title first when there is no title field, then the
    text, then the tags as #hashtags."""
    parts = []
    if title and post.title.strip():
        parts.append(post.title.strip())
    if post.text.strip():
        parts.append(post.text.strip())
    if hashtags and post.tags:
        parts.append(" ".join(f"#{t.replace(' ', '')}" for t in post.tags))
    return "\n\n".join(parts)


def _message(response: httpx2.Response) -> str:
    try:
        data = response.json()
    except ValueError:
        return response.text[:200].strip()
    if isinstance(data, dict):
        error = data.get("error")
        if isinstance(error, dict):
            for key in ("error_user_msg", "message", "description"):
                if error.get(key):
                    return str(error[key])
        for key in ("error_description", "message", "detail", "title"):
            if data.get(key):
                return str(data[key])
        errors = data.get("errors")
        if isinstance(errors, list) and errors and isinstance(errors[0], dict):
            first = errors[0]
            return str(first.get("message") or first.get("detail") or first)
        if isinstance(error, str):
            return error
    return response.text[:200].strip()


class Http:
    """Requests to one platform, with its errors turned into ``OfficialError``s."""

    def __init__(
        self,
        name: str,
        hosts: dict[str, str],
        *,
        base: str | None = None,
        transport: httpx2.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self.name = name
        self._hosts = hosts
        self._base = base.rstrip("/") if base else None
        self._transport = transport
        self.sleep = sleep

    def url(self, host: str, path: str, params: dict[str, Any] | list[tuple[str, str]] | None = None) -> str:
        """``params`` as pairs repeats a name (``uris=…&uris=…``)."""
        root = f"{self._base}/{host}" if self._base else self._hosts[host]
        query = f"?{urlencode(params)}" if params else ""
        return f"{root}{path}{query}"

    def call(
        self,
        method: str,
        url: str,
        *,
        token: str | None = None,
        submit: bool = False,
        expect: tuple[int, ...] = (),
        **kwargs: Any,
    ) -> httpx2.Response:
        """``url`` is ``url(...)`` or a link the platform gave (an upload URL). ``submit`` marks the
        request that publishes: if it fails without an answer, the outcome is unknown."""
        headers = dict(kwargs.pop("headers", None) or {})
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            with httpx2.Client(timeout=TIMEOUT, transport=self._transport, follow_redirects=False) as client:
                response = client.request(method, url, headers=headers, **kwargs)
        except httpx2.TransportError as exc:
            if submit:
                raise Unknown(f"发布请求发出后没有收到{self.name}的回应") from exc
            raise Unavailable(f"连接{self.name}失败，稍后重试") from exc
        if response.status_code in expect or response.is_success:
            return response
        message = _message(response)
        if response.status_code == 401:
            raise AuthExpired(f"{self.name}的授权已失效，请重新授权（{message}）")
        if response.status_code == 429:
            raise Rejected(f"{self.name}限制了请求频率，稍后再试（{message}）")
        if response.status_code >= 500:
            if submit:
                raise Unknown(f"{self.name}在发布时出错（{response.status_code}）：{message}")
            raise Unavailable(f"{self.name}暂时出错（{response.status_code}）：{message}")
        raise Rejected(f"{self.name}拒绝了请求：{message}")

    def json(self, method: str, url: str, **kwargs: Any) -> Any:
        response = self.call(method, url, **kwargs)
        try:
            return response.json()
        except ValueError:
            raise Unavailable(f"{self.name}返回了无法识别的内容") from None


class Connector:
    """One platform's official API. Subclasses fill in the class attributes and methods."""

    id: ClassVar[str]
    name: ClassVar[str]
    auth: ClassVar[str] = "oauth"
    """``oauth`` (a developer app, then the member authorizes) or ``password`` (an app password)."""
    hosts: ClassVar[dict[str, str]]
    scopes: ClassVar[tuple[str, ...]] = ()
    console: ClassVar[str] = ""
    """Where the developer app is registered."""
    pulls_media: ClassVar[bool] = False
    """The platform downloads pictures from a link, so the site needs a public address."""
    targets: ClassVar[str | None] = None
    """What the account posts to when it has several places (``主页``, ``画板``)."""
    pkce: ClassVar[bool] = False
    metrics_read: ClassVar[tuple[str, ...]] = ()
    """The post metrics ``metrics`` reads (names from ``METRICS``); empty: not connected."""
    metrics_need_auth: ClassVar[bool] = True
    """Reading metrics needs the account's tokens (False: the platform shows them publicly)."""
    metrics_batch: ClassVar[int] = 50
    """Most posts one ``metrics`` call asks about."""

    def __init__(self, http: Http) -> None:
        self.http = http

    def authorize_url(self, app: App, redirect_uri: str, state: str, challenge: str) -> str:
        raise NotImplementedError

    def exchange(self, app: App, code: str, redirect_uri: str, verifier: str) -> Grant:
        raise NotImplementedError

    def login(self, identifier: str, password: str) -> Grant:
        raise NotImplementedError

    def refresh(self, app: App | None, cred: Credential) -> Tokens | None:
        """New tokens, or None when the platform's tokens are not refreshed this way."""
        return None

    def publish(self, app: App | None, cred: Credential, post: Post, submitting: Submitting) -> Receipt:
        raise NotImplementedError

    def metrics(self, app: App | None, cred: Credential | None, post_ids: list[str]) -> dict[str, Counts]:
        """Current metrics of the account's posts (``Receipt.post_id``s, at most ``metrics_batch``).
        Posts the platform does not return (deleted, not visible) are left out. Read-only."""
        raise NotConnected(f"{self.name}的帖子数据还没有接入")

    def need_urls(self, media: list[Media]) -> list[str]:
        urls = [m.url for m in media if m.url]
        if len(urls) != len(media):
            raise NotReady(f"{self.name}从链接下载图片：请先在「设置 → 海外平台」填写对外访问地址")
        return urls
