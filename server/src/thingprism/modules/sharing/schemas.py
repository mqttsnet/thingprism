import uuid
from typing import Literal

from pydantic import BaseModel, Field

ShareKind = Literal["pool", "seat", "proxy", "toolkit"]


class ShareRef(BaseModel):
    """Something that can be given to a member."""

    kind: ShareKind
    target_id: uuid.UUID | None = None
    """``None`` for ``toolkit``, of which there is one."""


class SeatPlanIn(BaseModel):
    provider: str = Field(max_length=40)
    name: str = Field(min_length=1, max_length=80)
    places: int = Field(ge=1, le=10_000)


class SeatPlanUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    places: int | None = Field(default=None, ge=1, le=10_000)


class SeatPlanOut(BaseModel):
    id: uuid.UUID
    provider: str
    name: str
    places: int
    taken: int
