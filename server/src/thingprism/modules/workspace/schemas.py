import enum
import uuid
from datetime import datetime

from pydantic import BaseModel, Field, model_validator

from thingprism.core.schemas import Reason
from thingprism.modules.identity.schemas import NewUser, RegistrationMode, UserOut
from thingprism.modules.notifications.schemas import MailDelivery
from thingprism.modules.sharing.schemas import ShareRef


class Role(enum.StrEnum):
    """Fixed roles. Order is from most to least privileged."""

    OWNER = "owner"
    ADMIN = "admin"
    MEMBER = "member"
    VIEWER = "viewer"


ROLE_RANK = {role: rank for rank, role in enumerate(reversed(list(Role)))}


class Feature(enum.StrEnum):
    """Product areas a workspace may use, switched on per workspace by platform admins.

    Each workspace-scoped router declares the one it belongs to (``requires_feature``); routers that
    every workspace needs (members, settings, notifications) declare none.
    """

    ACCOUNTS = "accounts"
    """Accounts, pools, instances, usage, proxies, devices and the toolkit."""
    GATEWAY = "gateway"
    """The model gateway for other apps, and this server's MCP address."""


FEATURE_LABELS = {
    Feature.ACCOUNTS: "账号与工作",
    Feature.GATEWAY: "网关与 MCP",
}

FEATURE_REQUIRES: dict[Feature, frozenset[Feature]] = {
    Feature.ACCOUNTS: frozenset(),
    Feature.GATEWAY: frozenset({Feature.ACCOUNTS}),
}
"""What else a feature needs to be useful: the gateway answers with the accounts' API keys."""


def ordered_features(features: object) -> list[Feature]:
    """Known features in catalogue order; unknown values (from a newer build) are dropped."""
    wanted = {str(f) for f in features} if isinstance(features, list | set | frozenset | tuple) else set()
    return [f for f in Feature if f.value in wanted]


class WorkspaceOut(BaseModel):
    id: uuid.UUID
    name: str
    role: Role
    custom_role_id: uuid.UUID | None = None
    custom_role_name: str | None = None
    features: list[Feature]
    """What this workspace may use; pages and commands of other features are hidden."""
    permissions: list[str]
    """What the member may do here: their custom role or the role's preset, less features the workspace lacks
    (``workspace/permissions.py``)."""


class WorkspaceLimits(BaseModel):
    """Caps a platform admin sets on one workspace. Empty: no limit."""

    max_members: int | None = Field(default=None, ge=1, le=100_000)
    max_accounts: int | None = Field(default=None, ge=0, le=1_000_000)


class WorkspacePlan(WorkspaceLimits):
    """Features and limits, for one workspace or as the defaults for new ones."""

    features: list[Feature]

    @model_validator(mode="after")
    def _complete(self) -> "WorkspacePlan":
        chosen = set(self.features)
        for feature in chosen:
            missing = FEATURE_REQUIRES[feature] - chosen
            if missing:
                names = "、".join(FEATURE_LABELS[m] for m in ordered_features(list(missing)))
                raise ValueError(f"开通「{FEATURE_LABELS[feature]}」需要同时开通「{names}」")
        self.features = ordered_features(self.features)
        return self


class SetupStatus(BaseModel):
    required: bool


class SetupIn(NewUser):
    setup_token: str = Field(min_length=1, max_length=256)
    workspace_name: str = Field(default="我的工作区", min_length=1, max_length=80)
    registration: RegistrationMode = RegistrationMode.CLOSED
    """Who else will use this server: nobody else (closed), people with a sign-up link, or anyone
    (open, each new account approved by a platform admin)."""


ROLE_LABELS = {
    Role.OWNER: "所有者",
    Role.ADMIN: "管理员",
    Role.MEMBER: "成员",
    Role.VIEWER: "只读",
}


class MemberOut(BaseModel):
    user_id: uuid.UUID
    email: str
    display_name: str
    role: Role
    custom_role_id: uuid.UUID | None = None
    custom_role_name: str | None = None
    joined_at: datetime


class LeftToDo(BaseModel):
    """Something only an admin can do, outside of ThingPrism, after a member has gone."""

    what: Reason
    url: str | None = None


class MemberRemoved(BaseModel):
    left_to_do: list[LeftToDo]


class MemberUpdate(BaseModel):
    role: Role
    custom_role_id: uuid.UUID | None = None


class CustomRoleIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=200)
    permissions: list[str] = Field(min_length=1, max_length=64)


class CustomRoleUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=200)
    permissions: list[str] | None = Field(default=None, min_length=1, max_length=64)


class CustomRoleOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str
    permissions: list[str]
    member_count: int
    created_at: datetime


class InvitationCreate(BaseModel):
    role: Role = Role.MEMBER
    email: str | None = Field(default=None, max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    note: str = Field(default="", max_length=80)
    days: int = Field(default=7, ge=1, le=30)
    shares: list[ShareRef] = Field(default_factory=list, max_length=50)
    """What they can use as soon as they have joined. What is gone by then is left out."""
    send_email: bool = False
    """Mail the link to ``email`` (needs mail set up in 设置 → 发信邮箱)."""

    @model_validator(mode="after")
    def _email_to_send_to(self) -> "InvitationCreate":
        if self.send_email and not self.email:
            raise ValueError("要发送邀请邮件，请填写邮箱")
        return self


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
    email_delivery: MailDelivery | None = None
    """The invitation mail, when one was sent."""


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


# ---------------------------------------------------------------- platform administration


class AdminWorkspace(WorkspacePlan):
    """A workspace as platform admins see it: who owns it and how big it is, not what is in it."""

    id: uuid.UUID
    name: str
    created_at: datetime
    owners: list[UserOut]
    member_count: int
    account_count: int


class AdminWorkspacePage(BaseModel):
    items: list[AdminWorkspace]
    total: int


class NewWorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class PermissionOut(BaseModel):
    key: str
    label: str
    risk: str
    """``read``, ``write`` or ``admin``."""
    feature: Feature | None
    """The feature it belongs to; null for what every workspace has."""
    roles: list[Role]
    """Roles whose preset holds it."""
