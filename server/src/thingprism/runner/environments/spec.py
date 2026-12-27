"""What the server asks for when an account's page is to be opened or looked at."""

import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from thingprism.integrations.environment import EnvironmentSettings

from ..protocol import ProxySpec


class PageSpec(BaseModel):
    """One page of one account. Everything has been decided: ``timezone`` and ``locale`` are the values to
    use (``None``: the computer's own), and the proxy may be used now."""

    identity_id: uuid.UUID
    """Whose environment. All logins of one account share it."""
    provider: str
    url: str = Field(max_length=8192, repr=False)
    """May hold the one-time code of a sign-in."""
    settings: EnvironmentSettings = Field(default_factory=EnvironmentSettings)
    timezone: str | None = None
    locale: str | None = None
    proxy: ProxySpec | None = None
    """``None``: the account has none and uses the computer's network, which the user decided."""


class Check(PageSpec):
    """Look at the environment with a page of our own. Nothing of the account is opened."""

    url: str = "about:blank"
    exit_url: str | None = None
    """The address service, asked through the environment. ``None``: leave the exit out."""


class Seen(BaseModel):
    """What a web site would see. Numbers of the hardware are read to be compared, never to be set."""

    exit_ip: str | None = Field(default=None, max_length=64)
    timezone: str | None = Field(default=None, max_length=64)
    locale: str | None = Field(default=None, max_length=32)
    """What the page is told as the language."""
    dates: str | None = Field(default=None, max_length=32)
    """The language dates and numbers are written in."""
    webrtc: bool | None = None
    """True: WebRTC has no way out of its own, so it can tell no address."""
    system: str | None = Field(default=None, max_length=80)
    browser: str | None = Field(default=None, max_length=80)
    webgl_renderer: str | None = Field(default=None, max_length=200)
    webgl_hash: str | None = Field(default=None, max_length=16)
    canvas_hash: str | None = Field(default=None, max_length=16)
    at: datetime
