import enum
import uuid
import zoneinfo
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, Field, StringConstraints, field_validator

from thingprism.core.live import Live
from thingprism.core.schemas import Reason
from thingprism.integrations.providers.base import LoginMethod, ProviderKind, QuotaWindow, Use

MAX_TAGS = 20
Color = Annotated[str, StringConstraints(pattern=r"^([1-8]|h([0-9]|[1-9][0-9]|[12][0-9]{2}|3[0-5][0-9]))$")]
"""A slot of the palette, ``1`` to ``8``, or a hue, ``h0`` to ``h359``. How light and how strong it is
belongs to the theme."""


class AccountStatus(enum.StrEnum):
    OK = "ok"
    NEEDS_LOGIN = "needs_login"
    PAUSED = "paused"
    UNKNOWN = "unknown"
    """Nobody has looked yet: an imported key, for example."""


class ResetUseOut(BaseModel):
    """The latest time somebody used a reset of the account's quota."""

    state: Literal["running", "unsure", "done", "failed"]
    """``unsure``: no answer came. Using it again is the same attempt and takes no second one. ``failed``: it
    was not used."""
    message: Reason | None
    asked_at: datetime


class ResetsOut(BaseModel):
    """What the vendor has given to fill up the quota at once. Only a person uses one, and cannot undo it."""

    count: int
    until: datetime | None
    """When the first of them lapses; ``None``: not told, or never."""


class QuotaOut(BaseModel):
    windows: list[QuotaWindow]
    resets: ResetsOut | None = None
    """``None``: there are none, or the vendor does not say."""
    source: str
    observed_at: datetime | None
    """When the numbers were read; ``None``: never."""
    stale: bool
    """Too old to act on. The numbers are still the last ones read, with their time."""
    error: Reason | None
    """Why the latest reading failed."""


class Share(BaseModel):
    """What the account has in common with the other accounts of the same tool on its computer."""

    skills: bool = True
    mcp: bool = True
    history: bool = True
    """Without it a conversation cannot go on under another account."""


class AccountLoginOut(BaseModel):
    """One of an account's logins: for a tool, as an API key, or on the website."""

    account_id: uuid.UUID
    provider: str
    use: Use
    email: str | None
    plan: str | None
    status: AccountStatus
    status_reason: Reason | None
    quota: QuotaOut | None
    pool_id: uuid.UUID | None
    is_default: bool


class RestingModel(BaseModel):
    model: str
    until: datetime
    reason: Reason | None


class AccountOut(BaseModel):
    """A person's account at a vendor. ``id``, ``provider``, the status and the quota are those of the
    login that was added first; ``logins`` has all of them."""

    id: uuid.UUID
    vendor_id: str
    logins: list[AccountLoginOut]
    provider: str
    kind: ProviderKind
    use: Use
    login_method: LoginMethod
    name: str
    color: Color
    email: str | None
    plan: str | None
    expires_on: date | None
    tags: list[str]
    note: str
    status: AccountStatus
    status_reason: Reason | None
    is_default: bool
    pool_id: uuid.UUID | None
    proxy_id: uuid.UUID | None
    device_id: uuid.UUID | None
    timezone: str | None
    """``None``: follows the proxy's exit. ``device``: follows the computer. Else an IANA name."""
    locale: str | None
    cli_timezone: bool
    share: Share
    options: dict[str, Any]
    quota: QuotaOut | None
    """``None``: the provider reports none, or it is of an API key of the team, whose balance is only for who
    looks after its keys."""
    balance_alert: float | None
    reset_use: ResetUseOut | None = None
    cooldown_until: datetime | None
    cooldown_reason: Reason | None
    resting_models: list[RestingModel] = Field(default_factory=list)
    """Models it cannot be asked for now, while everything else works."""
    key_hint: str | None
    base_url: str | None
    has_otp: bool
    identity_hint: str | None
    vendor_workspace: str | None = None
    """What the vendor calls the workspace the sign-in is for. One address may be in several."""
    environment_note: Reason | None
    last_used_at: datetime | None
    created_at: datetime


def clean(values: list[str], limit: int) -> list[str]:
    seen = dict.fromkeys(v.strip() for v in values if v.strip())
    return list(seen)[:limit]


class AccountQuota(Live):
    """What is left of an account was read again, or could not be read."""

    kind: Literal["account.quota"] = "account.quota"
    account_id: uuid.UUID


def _names(value: list[str]) -> list[str]:
    return list(dict.fromkeys(name for one in value if (name := one.strip())))


ModelNames = Annotated[
    list[Annotated[str, Field(max_length=200)]], Field(max_length=200), AfterValidator(_names)
]
"""Names of models that somebody has typed, for a service that gives no list."""


class AccountModels(BaseModel):
    listed: bool
    """Its service gives a list of its models."""
    typed: list[str]
    """Names that somebody has typed and the list does not have, as they were typed."""


class AccountIn(BaseModel):
    """A new account with an API key. Every other kind is added by signing in (``POST /sign-ins``)."""

    provider: str = Field(max_length=40)
    name: str = Field(default="", max_length=80)
    color: Color | None = None
    """Left out: the slot that the fewest accounts have."""
    api_key: str = Field(default="", max_length=1000)
    """Empty only where the service wants none, such as a model on this computer."""
    base_url: str | None = Field(default=None, max_length=2048)
    options: dict[str, Any] = Field(default_factory=dict)
    proxy_id: uuid.UUID | None = None
    """Left out: the workspace's default proxy. ``null``: none, straight to the service."""
    pool_id: uuid.UUID | None = None
    models: ModelNames = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list, max_length=MAX_TAGS)
    note: str = Field(default="", max_length=500)


class AccountUpdate(BaseModel):
    """What is given changes; the rest stays. ``null`` clears where that means something."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    plan: str | None = Field(default=None, max_length=40)
    expires_on: date | None = None
    color: Color | None = None
    tags: list[str] | None = Field(default=None, max_length=MAX_TAGS)
    note: str | None = Field(default=None, max_length=500)
    paused: bool | None = None
    proxy_id: uuid.UUID | None = None
    timezone: str | None = Field(default=None, max_length=64)
    locale: str | None = Field(
        default=None, max_length=16, pattern=r"^(device|[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*)$"
    )
    cli_timezone: bool | None = None
    share: Share | None = None
    options: dict[str, Any] | None = None
    api_key: str | None = Field(default=None, min_length=1, max_length=1000)
    base_url: str | None = Field(default=None, max_length=2048)
    models: ModelNames | None = None
    """The names somebody types in place of the ones typed before; what the service lists stays."""
    balance_alert: float | None = Field(default=None, gt=0, le=1e9, allow_inf_nan=False)
    """Of an API key: tell once when less than this is left, in the currency of the service. Null: never."""

    @field_validator("tags")
    @classmethod
    def _no_blanks(cls, value: list[str] | None) -> list[str] | None:
        return None if value is None else clean(value, MAX_TAGS)

    @field_validator("timezone")
    @classmethod
    def _known_zone(cls, value: str | None) -> str | None:
        if value in (None, "device"):
            return value
        try:
            zoneinfo.ZoneInfo(value)
        except (zoneinfo.ZoneInfoNotFoundError, ValueError):
            raise ValueError("没有这个时区") from None
        return value


BatchAction = Literal[
    "pause", "resume", "wake", "delete", "refresh", "set_proxy", "set_pool", "add_tag", "remove_tag"
]


class AccountBatch(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    action: BatchAction
    value: str | None = Field(default=None, max_length=80)
    """The proxy's or pool's ID (``null``: none), or the tag."""


class Skipped(BaseModel):
    id: uuid.UUID
    reason: Reason


class AccountBatchResult(BaseModel):
    done: list[uuid.UUID]
    skipped: list[Skipped]


class AccountImport(BaseModel):
    text: str = Field(min_length=1, max_length=200_000)
    """One account per line, or a CSV with a header, such as our own export. See ``transfer``."""


class ImportSkipped(BaseModel):
    line: int
    reason: Reason


class AccountImportResult(BaseModel):
    created: list[AccountOut]
    skipped: list[ImportSkipped]


class CcSwitchService(BaseModel):
    """A service with an API key that CC Switch has, once for all tools that use it there."""

    rows: list[str]
    """What to ask for to take it over."""
    name: str
    provider: str
    """What the account will be of: the vendor whose address it is, or a service of one's own."""
    base_url: str | None
    """``None``: the vendor's own."""
    speaks: list[str]
    key_hint: str
    """The end of the key. The key itself has not been sent."""
    tools: list[str]
    own_proxy: bool
    """CC Switch reaches it through a proxy of its own. That is not taken along."""
    known: bool
    """This key is here already."""


class CcSwitchSkipped(BaseModel):
    name: str
    reason: Reason


class CcSwitchFound(BaseModel):
    found: bool
    """Whether CC Switch is on that computer."""
    services: list[CcSwitchService]
    left_out: list[CcSwitchSkipped]
    """What cannot be taken over, a subscription's sign-in above all."""


class CcSwitchTake(BaseModel):
    rows: list[str] = Field(min_length=1, max_length=2000)


class CcSwitchTaken(BaseModel):
    created: list[AccountOut]
    skipped: list[CcSwitchSkipped]


# ---------------------------------------------------------------- signing in

SignInStateName = Literal[
    "starting", "waiting_browser", "waiting_paste", "waiting_code", "checking", "done", "failed", "cancelled"
]


class SignInCreate(BaseModel):
    provider: str = Field(max_length=40)
    method: LoginMethod
    name: str = Field(default="", max_length=80)
    color: Color | None = None
    """For a new account. Left out: the slot that the fewest accounts have."""
    pool_id: uuid.UUID | None = None
    proxy_id: uuid.UUID | None = None
    """For a new account. Left out: the workspace's default proxy. ``null``: none, a direct connection."""
    device_id: uuid.UUID | None = None
    """``None``: this server's own computer."""
    seat_id: uuid.UUID | None = None
    """A seat of the team that was given to this member (``GET /team/mine``). It needs no other right."""
    account_id: uuid.UUID | None = None
    """Sign this account in again; with another provider of the same vendor: add that login to it."""
    api_key: str | None = Field(default=None, max_length=1000)
    base_url: str | None = Field(default=None, max_length=2048)
    options: dict[str, Any] = Field(default_factory=dict)
    models: ModelNames = Field(default_factory=list)
    """With these an API key is kept although its service shows a web page where the list should be."""
    place: Literal["builtin", "system_browser"] | None = None
    """For ``browser``: where the official page opens. ``builtin``: in the account's own window, out through
    its proxy. ``system_browser``, and when nothing is said: in the user's own, with this computer's network
    and whoever is signed in there."""
    browser: Literal["default", "chrome", "safari", "edge", "firefox", "brave", "arc", "chromium"] | None = (
        None
    )
    """Which one, for ``system_browser``."""


class KeyOfferIn(BaseModel):
    """An API key as a web page offers it."""

    address: str = Field(min_length=1, max_length=300)
    format: Literal["auto", "chat", "messages", "responses", "generate"] = "auto"
    api_key: str = Field(min_length=1, max_length=500, repr=False)


class KeyOfferOut(BaseModel):
    provider: str
    base_url: str | None
    """``None``: it is the vendor's own address."""
    host: str
    """Where the key goes once it is added."""
    options: dict[str, str]
    known: str | None
    """The account that has this key already."""


class SignInPaste(BaseModel):
    text: str = Field(min_length=1, max_length=8192)


class SignInOut(BaseModel):
    id: uuid.UUID
    provider: str
    method: LoginMethod
    state: SignInStateName
    url: str | None
    user_code: str | None
    message: Reason | None
    help: Reason | None = None
    """What to do about it."""
    account_id: uuid.UUID
    expires_at: datetime
    trace_id: str | None


class ExistingSignInOut(BaseModel):
    """A sign-in that is already on a computer, made by the official program."""

    device_id: uuid.UUID
    provider: str
    email: str | None
    identity_hint: str | None
    plan: str | None
    account_id: uuid.UUID | None
    """The account in the list that uses it."""


# ---------------------------------------------------------------- one-time codes, actions, settings


class OtpIn(BaseModel):
    secret: str = Field(min_length=8, max_length=1000)
    """The secret in base32, or the ``otpauth://`` address inside the QR code."""


class OtpCode(BaseModel):
    code: str
    seconds_left: int


class ActionOut(BaseModel):
    """Something only this provider offers."""

    name: str
    label: str
    risk: Literal["low", "high"]


class ActionIn(BaseModel):
    arguments: dict[str, Any] = Field(default_factory=dict)


class ActionRun(BaseModel):
    state: Literal["done", "running"]
    """``running``: the computer is at it; how it ended is in the trace."""
    message: Reason | None
    result: dict[str, Any]
    trace_id: str


class AccountSettingsIO(BaseModel):
    quota_refresh_minutes: int = Field(default=5, ge=5, le=60)
    """How often the quota of an account in use is read. Others are read half as often."""
    low_quota_percent: int = Field(default=15, ge=1, le=50)
    """Tell the admins when an account that is in no pool falls below it."""


class VendorOut(BaseModel):
    id: str
    name: str
    icon: str
    region: Literal["intl", "cn"]
    order: int
