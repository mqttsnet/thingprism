import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class OfficialAppOut(BaseModel):
    platform: str
    name: str
    auth: str
    """``oauth``: register a developer app, then each account authorizes. ``password``: each account
    signs in with an app password; nothing to register."""
    configured: bool
    client_id: str
    secret_hint: str | None
    scopes: list[str]
    console: str
    """Where the developer app is registered."""
    pulls_media: bool
    """The platform downloads pictures from links: the public address must reach this server."""
    targets: str | None
    """What an account chooses to post to (``主页``, ``画板``), if anything."""


class OfficialAppIn(BaseModel):
    client_id: str = Field(min_length=1, max_length=255)
    client_secret: str | None = Field(default=None, max_length=500)
    """Leave empty to keep the stored secret."""


class ChannelSettingsOut(BaseModel):
    public_url: str
    redirect_uri: str | None
    """The callback to register with every developer app; None until the public address is set."""


class ChannelSettingsIn(BaseModel):
    public_url: str = Field(max_length=255, pattern=r"^(https?://[^\s/]+(/[^\s]*)?)?$")


class ConnectionTarget(BaseModel):
    id: str
    name: str


class ConnectionOut(BaseModel):
    account_id: uuid.UUID
    platform: str
    name: str
    """The handle or name the platform gave."""
    targets: list[ConnectionTarget]
    target_id: str | None
    expires_at: datetime | None
    connected_at: datetime
    refresh_error: str | None


class ConnectStart(BaseModel):
    url: str
    """Open this in the browser: the platform asks the member to authorize, then returns here."""


class PasswordConnectIn(BaseModel):
    identifier: str = Field(min_length=1, max_length=253)
    """Handle or email."""
    password: str = Field(min_length=1, max_length=200)
    """An app password made for ThingPrism, never the account's main password."""


class TargetIn(BaseModel):
    target_id: str = Field(min_length=1, max_length=160)
