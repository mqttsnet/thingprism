import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7
from thingprism.core.schemas import Reason


class ToolkitItem(Timestamped, Base):
    """A skill, an MCP server or a rule.

    With a ``device_id`` it is what was found on that computer, in the tools' own files; those files
    decide, and a scan brings the row in line with them. Without one it belongs to the workspace and can
    be put on any member's computer.
    """

    __tablename__ = "toolkit_items"
    __table_args__ = (Index("ix_toolkit_items_place", "workspace_id", "device_id", "kind", "name"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"), index=True
    )
    kind: Mapped[str] = mapped_column(String(8))
    """``skill``, ``mcp`` or ``rule``."""
    name: Mapped[str] = mapped_column(String(120))
    """What the tools know it by. A rule has a name for people and is known by its id."""
    title: Mapped[str] = mapped_column(String(120), default="")
    description: Mapped[str] = mapped_column(String(500), default="")
    source: Mapped[str] = mapped_column(String(32))
    """``own``, ``github``, ``team``, ``cc_switch``, ``shared`` or the id of the tool it was found in."""
    origin: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    """Where to look for a new version: ``{"repo", "path", "ref", "commit"}``. ``installed``: a fingerprint
    of each file as it was installed; items from before 0.2.1 have none. ``last``: what the last update has
    changed (``ToolkitUpdate``)."""
    managed_by: Mapped[str | None] = mapped_column(String(32))
    """Another program that owns it and writes it again; here it is only switched on and off."""
    version: Mapped[str | None] = mapped_column(String(80))
    update_to: Mapped[str | None] = mapped_column(String(80))
    content: Mapped[str | None] = mapped_column(Text)
    """The text of a rule."""
    spec: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    """How an MCP server is started or reached, without secret values."""
    complete_sealed: Mapped[str | None] = mapped_column(Text)
    """The same with them, sealed. Only for servers added here or found on this server's own computer."""
    files: Mapped[list[str]] = mapped_column(JSON, default=list)
    script_files: Mapped[list[str]] = mapped_column(JSON, default=list)
    package: Mapped[str | None] = mapped_column(String(64))
    """A skill of the workspace: the name of its archive in the data directory."""
    digest: Mapped[str | None] = mapped_column(String(64))
    tools: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    """``{"name", "description", "enabled"}`` of each tool of an MCP server, from the last test."""
    tokens: Mapped[int | None]
    """Roughly how much of every conversation it takes up."""
    public: Mapped[bool] = mapped_column(default=False)
    """Also offered to other applications through the gateway."""
    status_reason: Mapped[Reason | None]
    """Why the last test failed; ``NULL``: it works, or was never tested."""
    checked_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class ToolkitState(Base):
    """What one tool on the item's computer has of it."""

    __tablename__ = "toolkit_states"

    item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("toolkit_items.id", ondelete="CASCADE"), primary_key=True
    )
    provider: Mapped[str] = mapped_column(String(32), primary_key=True)
    enabled: Mapped[bool] = mapped_column(default=False)
    fixed: Mapped[bool] = mapped_column(default=False)
    """On through a folder that several tools read: it cannot be switched off for this one alone."""
    differs: Mapped[bool] = mapped_column(default=False)
    """This tool has it in another form than most of the others."""


class ToolkitSignIn(Base):
    """A sign-in of ThingPrism's own at an MCP server: for reading which tools it has, and for offering it
    to other applications. The official tools sign in themselves and never get this one."""

    __tablename__ = "toolkit_sign_ins"

    item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("toolkit_items.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    """Who signed in: the server sees everything as done by this person."""
    url: Mapped[str] = mapped_column(String(2048))
    """The address it is for. When the server gets another one, the sign-in is not used there."""
    place: Mapped[dict[str, Any]] = mapped_column(JSON)
    """Where the server lets people sign in (``integrations.toolkit.sign_in.Place``)."""
    secrets_sealed: Mapped[str] = mapped_column(Text)
    """How the place knows us, and its tokens."""
    good_until: Mapped[datetime | None]
    """``NULL``: it was not said."""
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class ToolkitDevice(Base):
    """The last look at one computer: which tools and places there are."""

    __tablename__ = "toolkit_devices"

    device_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True
    )
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    tools: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    sources: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    problems: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    asked_at: Mapped[datetime | None]
    synced_at: Mapped[datetime | None]


class ToolkitSettings(Base):
    """Which places are left out of the list. No row means none."""

    __tablename__ = "toolkit_settings"

    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), primary_key=True
    )
    sources_off: Mapped[list[str]] = mapped_column(JSON, default=list)
