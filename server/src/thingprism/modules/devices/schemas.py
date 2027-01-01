"""What the devices API takes and gives."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from thingprism.core.schemas import Reason

RouteKind = Literal["self", "lan", "tailscale", "server"]
Use = Literal["view", "run", "manage"]
"""What may be done on a computer: look at quotas and windows, start and stop windows, sign accounts in
and out."""


class DeviceTool(BaseModel):
    provider: str
    mode: str
    version: str | None = None
    newer_version: str | None = None
    """There is a newer one. ``None``: there is none, or it is not known, or the two cannot be compared."""
    installed_by: Literal["command", "app", "other"] | None = None
    """``command``: by the fixed command, which upgrades it. ``app``: it came with the vendor's desktop app.
    ``other``: in another way, and is upgraded in that way. ``None``: the computer has not said."""
    path: str | None = None
    active_base_url: str | None = None
    active_model: str | None = None
    active_small_model: str | None = None
    active_managed: bool = False
    active_config_path: str | None = None
    takes_service: bool = False
    """A window of it can work with an API key or the gateway there."""


class DeviceTerminal(BaseModel):
    id: str
    name: str


class DeviceRoute(BaseModel):
    kind: RouteKind
    latency_ms: int | None = None
    """None: this way does not work; ``reason`` says why."""
    reason: Reason | None = None


class DeviceAllow(BaseModel):
    view: bool
    run: bool
    manage: bool


PackageAction = Literal["install", "upgrade"]


class ToolPackage(BaseModel):
    """An official tool that is being installed or upgraded on a computer, or was in the last day."""

    provider: str
    action: PackageAction
    state: Literal["running", "done", "failed"]
    reason: Reason | None = None
    output: str = ""
    """The last of what the installer wrote."""
    version: str | None = None
    """What is there since. While an upgrade goes on, what was there before."""
    trace_id: str | None = None
    started_at: datetime
    ended_at: datetime | None = None


class DeviceOut(BaseModel):
    id: uuid.UUID
    name: str
    kind: Literal["embedded", "runner", "peer"]
    os: str
    version: str
    is_this: bool
    """The computer this server runs on."""
    container: bool = False
    """The server in its container: official tools cannot be there, so it is no computer to work on."""
    problem: Reason | None = None
    """Why it cannot work although it is there: another version."""
    clock: Reason | None = None
    """Its clock is wrong. Times are corrected; what the vendors say about its sign-ins may not be."""
    online: bool
    last_seen_at: datetime | None
    owner_id: uuid.UUID | None
    access: Literal["owner", "workspace"]
    mine: bool
    """Whether the member may use it. Otherwise only its name is told, everything else is empty."""
    route: RouteKind | None
    routes: list[DeviceRoute]
    tools: list[DeviceTool]
    packages: list[ToolPackage] = []
    """Tools that are being installed or upgraded, and how that ended. Told to whom the computer belongs."""
    terminals: list[DeviceTerminal]
    accounts: int
    allow: DeviceAllow
    """For a paired computer: what it may do here. For a plain runner: what may be done on it."""
    granted: DeviceAllow | None
    """For a paired computer: what may be done there from here. It is set there, not here."""
    keep_awake: bool
    """Whether it stays awake while a window works there. The screen may go dark, and never on battery."""
    awake: Literal["off", "idle", "battery", "holding", "unavailable"] | None
    """What it is doing about that now: ``holding`` keeps it awake, ``battery`` would, if it were plugged in,
    ``unavailable``: its system has no way. ``None``: it has not said."""


class DeviceUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    access: Literal["owner", "workspace"] | None = None
    allow: DeviceAllow | None = None
    keep_awake: bool | None = None


class ToolPath(BaseModel):
    path: str | None = Field(default=None, max_length=1024)
    """None: find it again without help."""
    mode: Literal["desktop", "cli"] = "cli"


class ToolApplyAccountIn(BaseModel):
    """Switch a local CLI program directly to a ThingPrism API key / custom gateway account."""

    account_id: uuid.UUID
    model: str | None = Field(default=None, max_length=120)
    small_model: str | None = Field(default=None, max_length=120)
    """For small tasks, where the tool has a second one. Left out: the same as ``model``."""


class ToolApplyGatewayIn(BaseModel):
    """Switch a local CLI program directly to ThingPrism's local gateway (with pool auto-failover)."""

    pool_id: uuid.UUID | None = None
    model: str | None = Field(default=None, max_length=120)
    small_model: str | None = Field(default=None, max_length=120)
    """For small tasks, where the tool has a second one. Left out: the same as ``model``."""


class ToolApplyAccountOut(BaseModel):
    ok: bool
    provider: str
    account_name: str
    protocol: str
    base_url: str
    config_path: str


class ToolRevertAccountOut(BaseModel):
    ok: bool
    provider: str
    config_path: str | None = None


class PairingFile(BaseModel):
    architecture: str | None = None
    """Of the processor it is for: ``x64``, ``arm64``. ``None``: for all."""
    name: str
    address: str


class PairingByHand(BaseModel):
    """For a computer that cannot open GitHub: what to fetch on another one, and what to run where it was
    copied to. This server does not pass the files on: whoever had it in their hands could then run anything
    on every computer that is connected."""

    files: list[PairingFile]
    command: str


class PairingOut(BaseModel):
    """Shown once. ``link`` holds everything; the rest are other ways to hand it over."""

    id: uuid.UUID
    code: str
    link: str
    app_link: str
    """Opens the desktop app."""
    command: str | None
    """For a computer without a screen: fetches the program and connects. ``None``: this version was never
    published, so there is nothing to fetch."""
    by_hand: PairingByHand | None = None
    """The same in steps, as there is a ``command``."""
    problem: Reason | None = None
    """The link leads nowhere from another computer: this page was opened as ``localhost``."""
    expires_at: datetime


class PairingState(BaseModel):
    state: Literal["waiting", "used", "over"]
    device_id: uuid.UUID | None = None


class ExistingSignIn(BaseModel):
    """A sign-in that was on a computer before ThingPrism."""

    device_id: uuid.UUID
    provider: str
    email: str | None = None
    identity_hint: str | None = None
    plan: str | None = None


class CustomToolIn(BaseModel):
    """Any program that runs in a terminal. Do not put a key into the command: everybody who may use the
    computer sees it."""

    name: str = Field(min_length=1, max_length=40)
    command: str = Field(min_length=1, max_length=1000)
    """A program name or a whole path, and fixed arguments. It is not a shell line."""
    home_variable: str | None = Field(default=None, max_length=80)
    """The environment variable that tells the tool where to keep its things. With it every account has
    a directory of its own; without it there can be one account."""


class CustomToolOut(BaseModel):
    id: uuid.UUID
    provider: str
    device_id: uuid.UUID
    name: str
    command: str
    home_variable: str | None
    path: str
    """Where the program was found."""
