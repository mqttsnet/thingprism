import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Enum, ForeignKey, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped
from thingprism.core.ids import uuid7

from .schemas import Feature, Role


class Workspace(Timestamped, Base):
    __tablename__ = "workspaces"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    name: Mapped[str] = mapped_column(String(80))
    features: Mapped[list[Any]] = mapped_column(JSON, default=lambda: [f.value for f in Feature])
    """``Feature`` values this workspace may use (set by platform admins). ``create_workspace`` sets
    them from the defaults for new workspaces."""
    max_members: Mapped[int | None]
    max_accounts: Mapped[int | None]


class WorkspaceDefaults(Base):
    """Features and limits new workspaces start with. A single row, ``id = 1``; none means all
    features and no limits."""

    __tablename__ = "workspace_defaults"

    id: Mapped[int] = mapped_column(primary_key=True)
    features: Mapped[list[Any]] = mapped_column(JSON, default=list)
    max_members: Mapped[int | None]
    max_accounts: Mapped[int | None]
    updated_at: Mapped[datetime]
    updated_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))


class CustomRole(Timestamped, Base):
    """A workspace-defined permission set assigned to a member instead of a built-in preset."""

    __tablename__ = "custom_roles"
    __table_args__ = (UniqueConstraint("workspace_id", "name", name="uq_custom_roles_workspace_id_name"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(200), default="")
    permissions: Mapped[list[Any]] = mapped_column(JSON, default=list)


class Membership(Timestamped, Base):
    __tablename__ = "memberships"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[Role] = mapped_column(
        Enum(Role, name="role", native_enum=False, length=16, values_callable=lambda e: [r.value for r in e])
    )
    custom_role_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("custom_roles.id", ondelete="SET NULL"), index=True, default=None
    )


class Invitation(Timestamped, Base):
    """A link that adds whoever opens it to the workspace with ``role``. Single use, expires."""

    __tablename__ = "invitations"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[Role] = mapped_column(
        Enum(Role, name="role", native_enum=False, length=16, values_callable=lambda e: [r.value for r in e])
    )
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    email: Mapped[str | None] = mapped_column(String(254))
    note: Mapped[str] = mapped_column(String(80), default="")
    shares: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list, server_default=text("'[]'"))
    """What they are given when they join (``sharing.schemas.ShareRef``)."""
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    expires_at: Mapped[datetime]
    accepted_at: Mapped[datetime | None]
    accepted_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    revoked_at: Mapped[datetime | None]
