"""What the proxies API takes and gives."""

import uuid
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from thingprism.core.schemas import Reason

ProxyKindName = Literal["http", "https", "socks5"]
ProxyState = Literal["ok", "down", "changed", "unknown"]
Interval = Literal[0, 5, 10, 30]
_HOST = r"^[A-Za-z0-9._\-:\[\]]+$"


class ProxyExit(BaseModel):
    ip: str | None
    """``None`` for members: a proxy was given to them to use, not to know."""
    country: str | None
    """ISO 3166 code in capitals."""
    city: str | None
    isp: str | None
    timezone: str | None
    """IANA name."""
    locale: str | None
    """BCP 47 tag."""


class ProxyQuality(BaseModel):
    """What one website says about the exit. ``None``: it does not say."""

    source: str
    score: int | None = Field(default=None, ge=0, le=100)
    """The higher, the cleaner, whatever the website itself does."""
    type: Literal["datacenter", "residential", "mobile", "business"] | None = None
    native: bool | None = None
    human_percent: int | None = None
    vpn: bool | None = None
    open_proxy: bool | None = None
    tor: bool | None = None
    abuse: bool | None = None
    checked_at: datetime | None = None
    url: str
    """The page about this address, for a person to open."""
    reason: Reason | None = None
    """Why there is no answer, or no newer one."""


class ProxyReach(BaseModel):
    vendor_id: str
    latency_ms: int | None
    """``None``: it cannot reach this vendor."""


class ProxyOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: ProxyKindName
    host: str | None
    port: int | None
    """Both ``None`` for members, as are the user name, the exit's address and what is said about it."""
    username: str | None
    password_hint: str | None
    device_id: uuid.UUID | None
    """The computer it is checked from; empty: this server."""
    state: ProxyState
    error: Reason | None
    exit: ProxyExit | None
    pending_exit: ProxyExit | None
    latency_ms: int | None
    history: list[int]
    """Latencies of the last checks, newest last; 0: failed."""
    checked_at: datetime | None
    quality: ProxyQuality | None
    quality_source: str | None
    """This proxy's own choice; empty: the workspace's."""
    same_exit_as: uuid.UUID | None
    """An older proxy that comes out at the same address."""
    accounts: int
    expires_on: date | None
    on_down: Literal["pause", "backup"]
    backup_id: uuid.UUID | None
    hold_on_country_change: bool
    reach: list[ProxyReach]
    created_at: datetime


class _Settings(BaseModel):
    expires_on: date | None = None
    on_down: Literal["pause", "backup"] = "pause"
    backup_id: uuid.UUID | None = None
    hold_on_country_change: bool = True
    quality_source: str | None = Field(default=None, max_length=24)
    device_id: uuid.UUID | None = None


class ProxyIn(_Settings):
    """Either ``address``, one line in any usual form, or its parts."""

    name: str | None = Field(default=None, max_length=80)
    """Empty: named after the place where it comes out."""
    address: str | None = Field(default=None, max_length=1000)
    kind: ProxyKindName | None = None
    host: str | None = Field(default=None, max_length=253, pattern=_HOST)
    port: int | None = Field(default=None, ge=1, le=65535)
    username: str | None = Field(default=None, max_length=128)
    password: str | None = Field(default=None, max_length=256)

    @model_validator(mode="after")
    def _one_way(self) -> "ProxyIn":
        if not (self.address and self.address.strip()) and not (self.host and self.port):
            raise ValueError("address, or host and port")
        return self


class ProxyUpdate(BaseModel):
    """Only the fields that are sent change."""

    name: str | None = Field(default=None, max_length=80)
    address: str | None = Field(default=None, max_length=1000)
    kind: ProxyKindName | None = None
    host: str | None = Field(default=None, max_length=253, pattern=_HOST)
    port: int | None = Field(default=None, ge=1, le=65535)
    username: str | None = Field(default=None, max_length=128)
    password: str | None = Field(default=None, max_length=256)
    """An empty text removes it."""
    expires_on: date | None = None
    on_down: Literal["pause", "backup"] | None = None
    backup_id: uuid.UUID | None = None
    hold_on_country_change: bool | None = None
    quality_source: str | None = Field(default=None, max_length=24)
    device_id: uuid.UUID | None = None


class ProxyImport(BaseModel):
    text: str = Field(min_length=1, max_length=200_000)
    kind: ProxyKindName | None = None
    """For lines that do not say their type; empty: guessed from the port."""
    quality_source: str | None = Field(default=None, max_length=24)


class PastedLine(BaseModel):
    number: int
    text: str
    """The line without its password."""


class ProxyImportFailure(BaseModel):
    line: PastedLine
    reason: Reason


class ProxyImportResult(BaseModel):
    added: list[ProxyOut]
    failed: list[ProxyImportFailure]


class ProxyCheckIn(BaseModel):
    ids: list[uuid.UUID] | None = Field(default=None, max_length=500)
    """Empty: all."""


class ProxyDistributed(BaseModel):
    accounts: int
    """How many accounts got a proxy."""


class LocalProxyOut(BaseModel):
    """A proxy program that runs on this computer."""

    kind: ProxyKindName
    host: str
    port: int
    program: str
    """Which program it probably is; empty when unknown."""
    is_system: bool
    added: bool
    """Already in the list."""


class QualitySourceOut(BaseModel):
    id: str
    name: str
    description: str
    automatic: bool
    """Whether scores come by themselves. Otherwise only the page can be opened."""
    is_default: bool
    page_url: str
    """With ``{ip}`` where the address goes."""


class ProxySettingsIO(BaseModel):
    interval_minutes: Interval = 10
    """0: no scheduled checks."""
    quality_source: str = Field(default="coffee", max_length=24)
    warn_below: int | None = Field(default=60, ge=0, le=100)
    default_proxy_id: uuid.UUID | None = None
    """What new accounts get."""
