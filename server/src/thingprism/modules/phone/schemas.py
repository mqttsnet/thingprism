import enum
from datetime import datetime

from pydantic import BaseModel, Field

DEFAULT_PORT = 8736
"""The port phones connect to on a desktop or source install; the same as the Docker image's."""


class PhoneAccessIn(BaseModel):
    enabled: bool
    port: int = Field(default=DEFAULT_PORT, ge=1024, le=65535)


class PhoneAccessOut(BaseModel):
    """允许手机连接: a second listener on every interface, for desktop and source installs."""

    available: bool
    """False for Docker deployments: the container's port mapping decides what phones reach."""
    enabled: bool
    port: int
    running: bool
    error: str | None
    """Why the listener is not running although it is on: ``port_in_use``, ``port_forbidden`` or
    ``start_failed``."""


class AddressKind(enum.StrEnum):
    PUBLIC = "public"
    """``THINGPRISM_PUBLIC_URL``, e.g. HTTPS behind Nginx."""
    LAN = "lan"
    """A private IPv4 address of this machine, with the phone port."""
    TAILSCALE = "tailscale"
    """An address of this machine in 100.64.0.0/10, with the phone port."""
    CURRENT = "current"
    """The address this page was opened at."""


class PhoneAddress(BaseModel):
    url: str
    kind: AddressKind
    interface: str = ""
    """The network interface (``en0``, ``tailscale0``) of a LAN or Tailscale address, when known."""


class PhoneInfo(BaseModel):
    """What a member needs to connect a phone: the addresses it could use, and the listener."""

    deployment: str
    addresses: list[PhoneAddress]
    """Best first. The member picks which one the pairing code carries."""
    warning: str | None
    """``loopback``: the only address is this computer's own (Docker bound to 127.0.0.1, no public
    address); ``phone_access_off``: 允许手机连接 is off and there is no public address."""
    access: PhoneAccessOut | None
    """Desktop and source installs only."""
    manage: bool
    """The member may turn phone access on and off (super admins)."""


class PairingCodeOut(BaseModel):
    code: str
    """Shown once, in the QR code ``thingprism://pair?server=<address>&code=<code>``."""
    expires_at: datetime


class PairIn(BaseModel):
    code: str = Field(min_length=1, max_length=128)
