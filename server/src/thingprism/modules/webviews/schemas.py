"""What the page 对话 is told about the official pages of accounts."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from thingprism.core.schemas import Reason
from thingprism.integrations.environment import Applies, Engine

WebViewState = Literal["opening", "open", "cut", "closed"]


class WebViewOpen(BaseModel):
    account_id: uuid.UUID
    """A login on a website (``use`` is ``chat``)."""
    device_id: uuid.UUID | None = None
    """The computer to open it on. ``None``: where it was last, or this server's own."""
    native: bool = False
    """This client is the desktop app and can show the page inside its window (``web_view_support``)."""


class WebViewOut(BaseModel):
    id: uuid.UUID
    account_id: uuid.UUID
    provider: str
    title: str
    """Name of the site."""
    host: str
    engine: Engine
    device_id: uuid.UUID | None
    state: WebViewState
    reason: Reason | None
    note: Reason | None
    """Why it opens in another way than the account is set."""
    zoom: int
    signed_in: bool | None
    applies: Applies
    """Which settings of the environment reach the page there. ``signed_in`` false: the page is in a
    browser of its own, which does not tell who is signed in. The user confirms it once."""
    shown_at: datetime


class WebViewZoom(BaseModel):
    percent: int = Field(ge=50, le=200)


# ---------------------------------------------------------------- for the desktop shell only


class ShellRelay(BaseModel):
    """The way out of one page: a relay on this computer, with a password that is good for it alone."""

    host: str = "127.0.0.1"
    port: int
    username: str | None
    password: str | None = Field(repr=False)


class ShellView(BaseModel):
    """Everything the shell needs for one page. It never passes through the web client."""

    id: uuid.UUID
    title: str
    url: str
    hosts: list[str]
    sign_in_hosts: list[str]
    data_key: str
    """32 hexadecimal digits: the name of the account's own data store, the same for good."""
    relay: ShellRelay | None
    """``None``: the user gave this account no proxy."""
    timezone: str | None
    locale: str | None
    geolocation: Literal["deny", "ask"]
    zoom: int
    reading_script: str
    """Looks at the page and returns a ``PageReading`` as JSON. The same for every site."""
    reading_every_seconds: int


class ShellState(BaseModel):
    state: Literal["open", "closed", "failed"]
    detail: str = Field(default="", max_length=500)
    """For the log."""
