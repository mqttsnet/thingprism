import enum
import uuid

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
