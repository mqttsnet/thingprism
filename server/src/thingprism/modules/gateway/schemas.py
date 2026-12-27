"""What the gateway's own API takes and gives. The requests of applications have the shapes of the
three model protocols and are not described here."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from thingprism.core.schemas import Reason, TokenCount

GatewayScope = Literal["local", "lan", "server"]


class GatewaySettingsIn(BaseModel):
    enabled: bool = True
    scope: GatewayScope = "local"
    """Who may connect: this computer, the same network, or anybody who reaches the server."""


class GatewayAddresses(BaseModel):
    """Where applications reach it. ``/v1`` and ``/mcp`` come after it."""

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
    monthly_token_limit: int | None = Field(default=None, ge=1)
    models: list[str] | None = Field(default=None, max_length=500)
    """Empty: all."""
    mcp: bool = False


class GatewayAppUpdate(BaseModel):
    """Only the fields that are sent change."""

    name: str | None = Field(default=None, min_length=1, max_length=80)
    icon: str | None = Field(default=None, max_length=32)
    pool_id: uuid.UUID | None = None
    monthly_token_limit: int | None = Field(default=None, ge=1)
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
    monthly_token_limit: int | None
    used_tokens: int
    """This month."""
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


class GatewayModelOut(BaseModel):
    name: str
    alias_of: str | None
    enabled: bool
    order: list[GatewayModelStep]
    """Which accounts answer it, the first one first."""


class GatewayModelUpdate(BaseModel):
    enabled: bool | None = None
    order: list[uuid.UUID] | None = Field(default=None, max_length=200)
    """Accounts in the order to try them. An empty list lets the pool decide again."""


class GatewayAliasIn(BaseModel):
    name: str = Field(min_length=1, max_length=200, pattern=r"^\S(.*\S)?$")
    """A trailing ``*`` stands for any ending: ``claude-*``."""
    alias_of: str = Field(min_length=1, max_length=200)


class GatewayRouteStep(BaseModel):
    provider: str
    account_id: uuid.UUID | None
    reason: Reason | None = None
    """Why it was left; empty for the one that answered."""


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
