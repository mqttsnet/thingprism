"""What a person chooses for the environment of one account."""

import zoneinfo
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

LOCALE = r"^(device|[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*)$"


def known_zone(value: str | None) -> str | None:
    """``None``: follow the proxy's exit. ``device``: follow the computer. Else an IANA name."""
    if value is None or value == "device":
        return value
    try:
        zoneinfo.ZoneInfo(value)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError):
        raise ValueError("没有这个时区") from None
    return value


class WindowSettings(BaseModel):
    """``auto``: the browser remembers where the window was. ``fixed``: the same size every time."""

    model_config = ConfigDict(extra="ignore")

    mode: Literal["auto", "fixed"] = "auto"
    width: int = Field(default=1280, ge=400, le=7680)
    height: int = Field(default=860, ge=400, le=4320)


class EnvironmentSettings(BaseModel):
    """The defaults are the safe side. Nothing here can turn a proxied account into a direct one."""

    model_config = ConfigDict(extra="ignore")

    timezone: str | None = Field(default=None, max_length=64)
    locale: str | None = Field(default=None, max_length=16, pattern=LOCALE)
    geolocation: Literal["deny", "ask"] = "deny"
    """``ask``: the browser asks the user. Another place than the real one is never reported."""
    webrtc_proxy_only: bool = True
    block_local: bool = True
    """Pages may not look at this computer or its network."""
    stop_when_proxy_down: bool = True
    """False: the window opens and shows that the proxy does not answer. It never goes out directly."""
    on_ip_change: Literal["tell", "stop"] = "tell"
    """Another address in the same country."""
    stop_on_country_change: bool = True
    engine: Literal["auto", "embedded", "browser"] = "auto"
    window: WindowSettings = Field(default_factory=WindowSettings)

    @field_validator("timezone")
    @classmethod
    def _zone(cls, value: str | None) -> str | None:
        return known_zone(value)
