"""What an export file says. Written by one ThingPrism, read by another: every length and number has a
limit, and unknown fields are left out, so that a later version may add some.

Accounts, proxies and pools name each other with short keys that mean something only inside the file.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from dataclasses import field as dataclass_field
from datetime import date, datetime
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, Field, StringConstraints, ValidationError, field_validator, model_validator

from thingprism import __version__
from thingprism.core.reasons import reason
from thingprism.integrations.bundle import MAX_PARTS, BundleError
from thingprism.integrations.providers.base import LoginMethod
from thingprism.modules.accounts.schemas import MAX_TAGS, Color, ModelNames, Share
from thingprism.modules.pools.schemas import OnLow, PoolUse, Strategy, WhenEmpty
from thingprism.modules.proxies.schemas import ProxyExit, ProxyKindName

VERSION = 1
MAX_ACCOUNTS = 500
MAX_ENVIRONMENT = 40
Key = Annotated[str, StringConstraints(pattern=r"^[a-z][0-9]{1,5}$")]
Short = Annotated[str, StringConstraints(max_length=80)]
Tag = Annotated[str, StringConstraints(max_length=500)]


class Seen(BaseModel):
    """What a website last saw of an account, or of a computer. For comparing and showing only: nothing
    here is ever set. ``None``: not known."""

    exit_ip: str | None = Field(default=None, max_length=64)
    timezone: str | None = Field(default=None, max_length=64)
    locale: str | None = Field(default=None, max_length=35)
    system: str | None = Field(default=None, max_length=80)
    browser: str | None = Field(default=None, max_length=80)
    webgl_renderer: str | None = Field(default=None, max_length=200)
    webgl_hash: str | None = Field(default=None, max_length=64)
    canvas_hash: str | None = Field(default=None, max_length=64)
    at: datetime | None = None


class Place(BaseModel):
    """Where in a pool a login was."""

    pool: Key
    position: int = Field(ge=0, le=10_000)
    backup: bool = False
    paused: bool = False
    limit_five_hour: int | None = Field(default=None, ge=0, le=100)
    weight: int = Field(default=1, ge=1, le=10)
    max_concurrency: int | None = Field(default=None, ge=1, le=500)


class SealedSignIn(BaseModel):
    """The login's sign-in, sealed by the computer it was on."""

    part: int = Field(ge=1, le=MAX_PARTS)
    """Which part of the file it is. An empty part: it could not be taken along."""
    private: str = Field(pattern=r"^[A-Za-z0-9+/]{43}=$", repr=False)
    """The key that opens it, in base64."""


class Login(BaseModel):
    key: Key
    provider: str = Field(max_length=40)
    method: LoginMethod
    email: str | None = Field(default=None, max_length=254)
    plan: str | None = Field(default=None, max_length=40)
    expires_on: date | None = None
    identity_key: str | None = Field(default=None, max_length=64)
    workspace: str | None = Field(default=None, max_length=120)
    """What the vendor calls the workspace it is for. Not in files from before 0.2.0."""
    api_key: str | None = Field(default=None, max_length=1000, repr=False)
    base_url: str | None = Field(default=None, max_length=2048)
    share: Share = Field(default_factory=Share)
    options: dict[str, Any] = Field(default_factory=dict)
    models: ModelNames = Field(default_factory=list)
    """Names somebody has typed, for a service that gives no list. Older files have none."""
    place: Place | None = None
    sign_in: SealedSignIn | None = None


class Account(BaseModel):
    key: Key
    name: str = Field(min_length=1, max_length=80)
    color: Color | None = None
    tags: list[Tag] = Field(default_factory=list, max_length=MAX_TAGS)
    note: str = Field(default="", max_length=500)
    cli_timezone: bool = False
    otp: str | None = Field(default=None, max_length=1000, repr=False)
    """The secret of its one-time codes, as an ``otpauth://`` address."""
    proxy: Key | None = None
    """``None``: it went out directly."""
    environment: dict[str, Any] = Field(default_factory=dict, max_length=MAX_ENVIRONMENT)
    """Checked by the module it belongs to when it is restored."""
    seen: Seen = Field(default_factory=Seen)
    logins: list[Login] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def _one_login_each(self) -> Self:
        if len({login.provider for login in self.logins}) != len(self.logins):
            raise ValueError("two logins for one provider")
        return self


class Proxy(BaseModel):
    key: Key
    name: str = Field(min_length=1, max_length=80)
    kind: ProxyKindName
    host: str = Field(max_length=253, pattern=r"^[A-Za-z0-9._\-:\[\]]+$")
    port: int = Field(ge=1, le=65535)
    username: str | None = Field(default=None, max_length=128)
    password: str | None = Field(default=None, max_length=256, repr=False)
    expires_on: date | None = None
    hold_on_country_change: bool = True
    backup: Key | None = None
    """The proxy that stands in while this one is down."""
    exit: ProxyExit | None = None
    """Where it came out when the file was written. Compared, never believed."""


class Pool(BaseModel):
    key: Key
    name: str = Field(min_length=1, max_length=80)
    use: PoolUse
    provider: str | None = Field(default=None, max_length=40)
    strategy: Strategy
    limit_five_hour: int = Field(ge=0, le=100)
    limit_week: int = Field(ge=0, le=100)
    on_low: OnLow
    when_empty: WhenEmpty
    sticky: bool


class Made(BaseModel):
    at: datetime
    version: str = Field(default=__version__, max_length=32)
    computer: Short = ""
    system: Short = ""
    sign_ins_until: datetime | None = None
    """The sign-ins in the file are taken in until then; afterwards they may be back where they were."""


class Content(BaseModel):
    version: Literal[1] = VERSION
    made: Made
    accounts: list[Account] = Field(max_length=MAX_ACCOUNTS)
    proxies: list[Proxy] = Field(default_factory=list, max_length=MAX_ACCOUNTS * 2)
    pools: list[Pool] = Field(default_factory=list, max_length=MAX_ACCOUNTS)

    @field_validator("made")
    @classmethod
    def _with_a_zone(cls, value: Made) -> Made:
        if value.at.tzinfo is None or (value.sign_ins_until and value.sign_ins_until.tzinfo is None):
            raise ValueError("a moment without its zone")
        return value

    @model_validator(mode="after")
    def _keys_lead_somewhere(self) -> Self:
        proxies, pools = [p.key for p in self.proxies], [p.key for p in self.pools]
        logins = [login for a in self.accounts for login in a.logins]
        own = [a.key for a in self.accounts] + [login.key for login in logins] + proxies + pools
        parts = [login.sign_in.part for login in logins if login.sign_in is not None]
        if len(set(own)) != len(own) or len(set(parts)) != len(parts):
            raise ValueError("a key is used twice")
        named = {a.proxy for a in self.accounts} | {p.backup for p in self.proxies}
        if not (named - {None}) <= set(proxies):
            raise ValueError("a proxy is missing")
        if not {login.place.pool for login in logins if login.place} <= set(pools):
            raise ValueError("a pool is missing")
        return self

    def dump(self) -> bytes:
        return self.model_dump_json(exclude_none=True).encode()


@dataclass(frozen=True, slots=True)
class Opened:
    """A file somebody typed the right password for."""

    content: Content
    parts: list[bytes] = dataclass_field(repr=False)
    taken: set[bytes] = dataclass_field(default_factory=set, repr=False)
    """The parts this server has taken in already."""

    def carried(self, login: Login, now: datetime) -> bytes | None:
        """The login's sign-in, still sealed. ``None``: it did not come along, or came too late: by now it
        may be back on its computer, and it must not be in two places. Neither may it be taken in twice."""
        part = self._part(login, now)
        return None if part in self.taken else part

    def used(self, login: Login, now: datetime) -> bool:
        return self._part(login, now) in self.taken

    def _part(self, login: Login, now: datetime) -> bytes | None:
        until = self.content.made.sign_ins_until
        if login.sign_in is None or until is None or until <= now:
            return None
        return self.parts[login.sign_in.part - 1] or None


def load(data: bytes, parts: Sequence[bytes]) -> Opened:
    """Raises ``BundleError``. The file is whole and the password was right, so whatever is wrong here was
    written that way: by a later version, or by somebody who wants to try what happens."""
    try:
        content = Content.model_validate_json(data)
    except ValidationError as exc:
        newer = any(e["loc"] == ("version",) for e in exc.errors(include_input=False, include_url=False))
        raise BundleError(reason("bundle_newer" if newer else "bundle_damaged")) from None
    numbers = [login.sign_in.part for a in content.accounts for login in a.logins if login.sign_in]
    if max(numbers, default=0) > len(parts):
        raise BundleError(reason("bundle_damaged"))
    return Opened(content, list(parts))
