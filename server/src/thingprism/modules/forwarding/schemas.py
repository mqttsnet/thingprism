import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from thingprism.core.schemas import Reason
from thingprism.modules.notifications.schemas import Category

ForwardPlace = Literal["wecom", "feishu", "dingtalk", "bark", "ntfy", "webhook"]


class ForwardTargetOut(BaseModel):
    id: uuid.UUID
    place: ForwardPlace
    hint: str
    """The host and the last characters of the address; the rest is never shown again."""
    has_secret: bool
    categories: list[Category]
    enabled: bool
    stopped: bool
    """It failed so often that nothing is sent there until a test arrives."""
    error: Reason | None
    last_sent_at: datetime | None
    created_at: datetime


class ForwardTargetIn(BaseModel):
    place: ForwardPlace
    address: str = Field(min_length=1, max_length=2048)
    secret: str | None = Field(default=None, max_length=500)
    """What the place signs or asks for: 飞书, 钉钉, ntfy (token), Webhook."""
    categories: list[Category] | None = Field(default=None, max_length=len(Category))
    """``None``: those where work stands still until somebody does something."""


class ForwardTargetUpdate(BaseModel):
    """Only the fields that are sent change. For another address, add another place."""

    categories: list[Category] | None = Field(default=None, max_length=len(Category))
    enabled: bool | None = None
