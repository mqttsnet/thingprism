"""What the gateway's own API takes and gives. The requests of applications have the shapes of the
model protocols and are not described here."""

import uuid
from datetime import datetime
from typing import Any, Literal, Self

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from thingprism.core.schemas import Reason, TokenCount
from thingprism.integrations.llm import Fix, Kind, Protocol

GatewayScope = Literal["local", "lan", "server"]


class GatewaySettingsIn(BaseModel):
    enabled: bool = True
    scope: GatewayScope = "local"
    """Who may connect: this computer, the same network, or anybody who reaches the server."""


class GatewayAddresses(BaseModel):
    """Where applications reach it. ``/v1``, ``/v1beta`` and ``/mcp`` come after it."""

    local: str
    lan: str | None
    server: str | None


class GatewayOut(GatewaySettingsIn):
    running: bool
    addresses: GatewayAddresses
    problem: Reason | None
    """Why it does not answer everybody it should."""


class GatewayAppIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    icon: str = Field(default="", max_length=32)
    pool_id: uuid.UUID | None = None
    """Empty: every API key of the workspace."""
    rpm_limit: int | None = Field(default=None, ge=1, le=10_000)
    daily_token_limit: int | None = Field(default=None, ge=1)
    monthly_token_limit: int | None = Field(default=None, ge=1)
    expires_at: AwareDatetime | None = None
    models: list[str] | None = Field(default=None, max_length=500)
    """Empty: all."""
    mcp: bool = False


class GatewayAppUpdate(BaseModel):
    """Only the fields that are sent change."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    icon: str | None = Field(default=None, max_length=32)
    pool_id: uuid.UUID | None = None
    enabled: bool | None = None
    rpm_limit: int | None = Field(default=None, ge=1, le=10_000)
    daily_token_limit: int | None = Field(default=None, ge=1)
    monthly_token_limit: int | None = Field(default=None, ge=1)
    expires_at: AwareDatetime | None = None
    models: list[str] | None = Field(default=None, max_length=500)
    mcp: bool | None = None


class GatewayAppOut(BaseModel):
    id: uuid.UUID
    name: str
    icon: str
    key_hint: str
    pool_id: uuid.UUID | None
    """Empty: every API key of the workspace, unless ``pool_gone``."""
    pool_gone: bool
    """Its pool was dissolved. It gets no answers until another one is chosen."""
    enabled: bool = True
    rpm_limit: int | None = None
    daily_token_limit: int | None = None
    used_tokens_today: int = 0
    monthly_token_limit: int | None
    used_tokens: int
    """This month."""
    expires_at: datetime | None = None
    expired: bool = False
    models: list[str] | None
    mcp: bool
    last_used_at: datetime | None
    connected: bool
    """It has sent at least one request."""
    created_at: datetime


class GatewayAppCreated(GatewayAppOut):
    key: str
    """The whole key, shown only now."""


class GatewayModelStep(BaseModel):
    provider: str
    account_id: uuid.UUID
    account_name: str
    typed: bool = False
    """Somebody has typed the name for this account; its service does not list it."""
    model: str | None = None
    """What its service calls it. That is the name for whoever asks the service without the gateway."""


class GatewayModelOut(BaseModel):
    name: str
    alias_of: str | None
    enabled: bool
    order: list[GatewayModelStep]
    """Which accounts answer it, the first one first."""
    fallbacks: list[str] = Field(default_factory=list)
    """Ordered fallback models tried when no account can answer this model."""
    makes: Kind | None = None
    """What it makes when it holds no conversation. Such a model is asked by its name at an endpoint of its
    own, and is never offered for a conversation."""
    maker: str | None = None
    """The vendor whose model it is, as far as the name tells. Who answers is in ``order``: a service that
    passes on requests offers the models of many."""


class GatewayModelUpdate(BaseModel):
    enabled: bool | None = None
    order: list[uuid.UUID] | None = Field(default=None, max_length=200)
    """Accounts in the order to try them. An empty list lets the pool decide again."""
    fallbacks: list[str] | None = Field(default=None, max_length=10)
    """Fallback models in priority order. An empty list clears cross-model fallbacks."""


class GatewayTestIn(BaseModel):
    """An account, a model, or both."""

    model: str | None = Field(default=None, min_length=1, max_length=200)
    """Empty: one of the account's own that is likely to cost little."""
    account_id: uuid.UUID | None = None
    """Empty: whoever would answer for the model now."""

    @model_validator(mode="after")
    def _names_something(self) -> Self:
        if self.model is None and self.account_id is None:
            raise ValueError("name a model or an account")
        return self


class GatewayTestOut(BaseModel):
    works: bool
    """It answers. With a ``problem`` as well: not with tools, or not in the format it is set to."""
    problem: Reason | None = None
    """What is in the way. Empty: everything works."""
    help: Reason | None = None
    """What to do about it."""
    fix: Fix | None = None
    """What of the account can be changed for that."""
    format: Protocol | None = None
    """The format to choose instead."""
    near: str | None = None
    """A model with nearly the same name."""
    said: str = ""
    """The service's own words, without secrets."""
    model: str = ""
    makes: Kind | None = None
    """It was asked for what it is for, and that is no conversation: embeddings."""
    account_id: uuid.UUID | None = None
    account_name: str = ""
    provider: str = ""
    latency_ms: int | None = None
    """The first answer."""


class UnsavedKeyIn(BaseModel):
    """An API key nobody has added yet, with what an account of it would have."""

    provider: str = Field(max_length=40)
    api_key: str = Field(default="", max_length=1000, repr=False)
    """Empty only where the service wants none."""
    base_url: str | None = Field(default=None, max_length=2048)
    """Empty: the vendor's own address."""
    options: dict[str, Any] = Field(default_factory=dict)
    proxy_id: uuid.UUID | None = None
    """``null``: none, straight to the service. Not named at all: the workspace's default, as an account gets
    it."""


class UnsavedKeyTestIn(UnsavedKeyIn):
    model: str | None = Field(default=None, min_length=1, max_length=200)
    """Empty: one of its own that is likely to cost little."""


class UnsavedModel(BaseModel):
    name: str
    """As the service calls it."""
    maker: str | None = None
    makes: Kind | None = None
    """What it is for instead of a conversation."""


class UnsavedKeyOut(BaseModel):
    """What is behind a key. Nothing of it was kept."""

    listed: bool
    """The service gives a list of its models."""
    models: list[UnsavedModel] = Field(default_factory=list)
    problem: Reason | None = None
    help: Reason | None = None
    fix: Fix | None = None
    said: str = ""
    """The service's own words, without secrets."""


class GatewayTestStep(BaseModel):
    """One line of a test that is followed: something is known, or all of it."""

    answers_after_ms: int | None = None
    """It answers. Whether it can use tools comes later."""
    result: GatewayTestOut | None = None


class GatewayCatalogRefreshOut(BaseModel):
    accounts: int
    models: int


class GatewayAliasIn(BaseModel):
    name: str = Field(min_length=1, max_length=200, pattern=r"^\S(.*\S)?$")
    """A trailing ``*`` stands for any ending: ``claude-*``."""
    alias_of: str = Field(min_length=1, max_length=200)


class GatewayRouteStep(BaseModel):
    provider: str
    account_id: uuid.UUID | None
    model: str | None = None
    reason: Reason | None = None
    """Why it was left; empty for the one that answered."""


GatewayRequestStatusFilter = Literal["all", "ok", "error", "fallback"]
GatewayClientOrigin = Literal["local", "lan", "remote"]
GatewayRequestOriginFilter = Literal["all", "local", "lan", "remote"]


class GatewayRequestStats(BaseModel):
    hours: int
    total: int
    succeeded: int
    failed: int
    """HTTP >= 400 excluding client disconnects (499)."""
    cancelled: int
    """Client disconnects (499), kept separate so they do not pollute error rates."""
    fell_back: int
    avg_duration_ms: int | None
    p95_duration_ms: int | None
    avg_ttft_ms: int | None
    today: list[int] | None = None
    """Requests in each hour of today that has begun, where the reader is; only when a time zone was given."""


class GatewayRequestOut(BaseModel):
    id: uuid.UUID
    at: datetime
    app_id: uuid.UUID | None
    app_name: str
    model: str
    route: list[GatewayRouteStep]
    note: Reason | None
    status: int
    tokens: TokenCount | None
    """Empty: the vendor reported none."""
    duration_ms: int | None
    first_output_ms: int | None
    trace_id: str | None
    client_ip: str | None = None
    client_scope: GatewayClientOrigin | None = None
