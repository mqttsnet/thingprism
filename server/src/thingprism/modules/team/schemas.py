import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from thingprism.core.schemas import Reason
from thingprism.modules.sharing.schemas import ShareRef
from thingprism.modules.workspace.schemas import LeftToDo, Role


class TeamSeat(BaseModel):
    seat_id: uuid.UUID
    name: str
    provider: str
    signed_in: bool
    remaining: int | None
    """Percent left of what is tightest; ``None``: not known, or not signed in yet."""


class SeatToRemove(BaseModel):
    """Taken back here, and still paid for at the vendor until it is removed there."""

    id: uuid.UUID
    name: str
    provider: str
    vendor: str
    person: str
    email: str | None
    """By which the vendor's page most likely lists them."""
    url: str | None
    """That page, or the vendor's instructions for it."""
    since: datetime


class TeamMember(BaseModel):
    user_id: uuid.UUID
    display_name: str
    email: str
    role: Role
    custom_role_id: uuid.UUID | None = None
    custom_role_name: str | None = None
    joined_at: datetime
    tokens: int
    """Of this calendar month (UTC), of what the team shares."""
    limit: int | None
    """Tokens a month; ``None``: as much as they want."""
    own_limit: bool
    """Set for them alone, and not the one for everybody."""
    seats: list[TeamSeat]
    shares: list[ShareRef]
    """Seats too. Admins and owners may use everything of the workspace without any."""
    private_accounts: int | None
    """How many accounts of their own they use here. More than that is nobody else's business. Only for
    admins, and for the member."""
    last_at: datetime | None
    """When they last used something of the team, within thirty days."""


class SharedThing(ShareRef):
    """Something that can be given to members, and who has it."""

    name: str
    """Empty for the toolkit."""
    provider: str | None = None
    places: int | None = None
    """Of a subscription with seats: how many there are."""
    user_ids: list[uuid.UUID]


class ShareChange(ShareRef):
    user_id: uuid.UUID
    shared: bool


class LimitIn(BaseModel):
    own: bool = True
    """False: back to what everybody has."""
    tokens: int | None = Field(default=None, ge=1)
    """``None`` with ``own``: no limit for them."""


class MyShare(ShareRef):
    name: str
    provider: str | None = None
    account_id: uuid.UUID | None = None
    """A seat: the account it was signed in with. ``None``: sign in with ``POST /sign-ins`` and
    ``seat_id``."""


class MyTeam(BaseModel):
    """What the team gave the member who asks."""

    shares: list[MyShare]
    tokens: int
    limit: int | None
    stopped: Reason | None
    """Why nothing of the team can be used at the moment."""


class Removal(BaseModel):
    """What happens when a member is removed, before anybody says yes."""

    left_to_do: list[LeftToDo]
    private_accounts: int
    seats: int
    shares: int


UsageBy = Literal["member", "account"]


class TeamUsageRow(BaseModel):
    user_id: uuid.UUID
    user_name: str
    """Empty: the person has no user here any more."""
    account_id: uuid.UUID
    account_name: str
    provider: str
    seat: bool
    tokens: int
    requests: int
    unknown_requests: int
    """Answers without numbers; their tokens are missing."""
    seconds: int | None
    """How long answers were being made for them. ``None``: nothing of it is known."""
    untimed: int
    """Answers of which the time is not known."""
    last_at: datetime | None


class TeamUsageGroup(BaseModel):
    id: uuid.UUID
    name: str
    provider: str | None
    tokens: int
    seconds: int | None
    last_at: datetime | None
    rows: list[TeamUsageRow]


class TeamUsage(BaseModel):
    since: datetime
    tokens: int
    seconds: int | None
    """The time of all people together."""
    people: int
    groups: list[TeamUsageGroup]
    """One for each member or account, those who used the most first."""


class TeamGroupIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    monthly_tokens: int | None = Field(default=None, ge=1)
    member_ids: list[uuid.UUID] = Field(default_factory=list)


class TeamGroupUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    monthly_tokens: int | None = Field(default=None, ge=1)
    member_ids: list[uuid.UUID] | None = None


class TeamGroupShareChange(ShareRef):
    shared: bool


class TeamGroupOut(BaseModel):
    id: uuid.UUID
    name: str
    monthly_tokens: int | None
    used_tokens: int
    member_ids: list[uuid.UUID]
    shares: list[ShareRef]
