"""The environment of an account as the page 环境 shows it."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from thingprism.core.schemas import Reason
from thingprism.integrations.environment import Applies, Engine, WindowSettings
from thingprism.integrations.environment.settings import LOCALE, known_zone
from thingprism.runner.environments import Seen

CheckItem = Literal["exit_ip", "timezone", "locale", "dates", "webrtc"]


class EnvironmentCheck(BaseModel):
    """The last look at the environment on this computer. The numbers of an earlier one stay when a new
    one fails, with their time in ``seen.at``."""

    state: Literal["running", "done", "failed"]
    reason: Reason | None
    seen: Seen | None
    differs: list[CheckItem]
    """What a web site sees otherwise than the account is set to."""
    checked_at: datetime | None


class EnvironmentOut(BaseModel):
    timezone: str | None
    """What was chosen. ``None``: follow the proxy's exit; ``device``: the computer; else the value."""
    locale: str | None
    used_timezone: str | None
    """What the pages get; ``None``: as the computer has it."""
    used_locale: str | None
    geolocation: Literal["deny", "ask"]
    webrtc_proxy_only: bool
    block_local: bool
    stop_when_proxy_down: bool
    on_ip_change: Literal["tell", "stop"]
    stop_on_country_change: bool
    engine: Literal["auto", "embedded", "browser"]
    window: WindowSettings
    used_engine: Engine | None
    """What a page would open with on this computer; ``None``: nothing here can do it."""
    applies: Applies
    """What of the above that engine really does there."""
    device_id: uuid.UUID | None
    """The computer this is about. ``None``: there is none yet."""
    opened_at: datetime | None
    blocked: Reason | None
    """Why no page would open now."""
    check: EnvironmentCheck | None


class EnvironmentUpdate(BaseModel):
    """What is given changes; the rest stays."""

    model_config = ConfigDict(extra="forbid")

    timezone: str | None = Field(default=None, max_length=64)
    locale: str | None = Field(default=None, max_length=16, pattern=LOCALE)
    geolocation: Literal["deny", "ask"] = "deny"
    webrtc_proxy_only: bool = True
    block_local: bool = True
    stop_when_proxy_down: bool = True
    on_ip_change: Literal["tell", "stop"] = "tell"
    stop_on_country_change: bool = True
    engine: Literal["auto", "embedded", "browser"] = "auto"
    window: WindowSettings = Field(default_factory=WindowSettings)

    @field_validator("timezone")
    @classmethod
    def _zone(cls, value: str | None) -> str | None:
        return known_zone(value)


class EnvironmentCheckIn(BaseModel):
    device_id: uuid.UUID | None = None
    """``None``: the computer its pages are opened on."""
