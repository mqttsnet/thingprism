import enum
import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from thingprism.modules.identity.schemas import NewUser


class Role(enum.StrEnum):
    """Fixed roles; see docs/product-blueprint.md §2. Order is from most to least privileged."""

    OWNER = "owner"
    ADMIN = "admin"
    OPERATOR = "operator"
    EDITOR = "editor"
    VIEWER = "viewer"


ROLE_RANK = {role: rank for rank, role in enumerate(reversed(list(Role)))}


class WorkspaceOut(BaseModel):
    id: uuid.UUID
    name: str
    role: Role


class SetupStatus(BaseModel):
    required: bool


class SetupIn(NewUser):
    setup_token: str = Field(min_length=1, max_length=256)
    workspace_name: str = Field(default="我的工作区", min_length=1, max_length=80)


ROLE_LABELS = {
    Role.OWNER: "所有者",
    Role.ADMIN: "管理员",
    Role.OPERATOR: "运营",
    Role.EDITOR: "编辑",
    Role.VIEWER: "只读",
}


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    display_name: str
    role: Role
    joined_at: datetime


class MemberUpdate(BaseModel):
    role: Role


class InvitationCreate(BaseModel):
    role: Role = Role.EDITOR
    email: str | None = Field(default=None, max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    note: str = Field(default="", max_length=80)
    days: int = Field(default=7, ge=1, le=30)


class InvitationOut(BaseModel):
    id: uuid.UUID
    role: Role
    email: str | None
    note: str
    created_by_name: str | None
    created_at: datetime
    expires_at: datetime
    status: str
    """``pending``, ``accepted``, ``expired`` or ``revoked``."""


class InvitationCreated(InvitationOut):
    token: str
    """Shown once: the link is ``/invite/<token>``. Only a digest is stored."""


class InvitationInfo(BaseModel):
    """What someone opening an invitation link sees before accepting."""

    workspace_name: str
    role: Role
    inviter_name: str | None
    email: str | None
    expires_at: datetime
    status: str


class InvitationAccept(BaseModel):
    """Empty when the visitor is logged in; otherwise the new account to create."""

    email: str | None = Field(default=None, min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    password: str | None = Field(default=None, min_length=10, max_length=256)
