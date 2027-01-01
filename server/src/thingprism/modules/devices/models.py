import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7
from thingprism.core.reasons import word
from thingprism.core.schemas import Reason


class Device(Timestamped, Base):
    """A computer that runs official tools for a workspace.

    ``embedded``: this server's own computer. ``runner``: a runner without an interface of its own that
    calls in with a token. ``peer``: another ThingPrism this one was paired with.
    """

    __tablename__ = "devices"
    __table_args__ = (
        # One embedded device per workspace, however many requests ask for it at once.
        Index(
            "uq_devices_embedded_workspace_id",
            "workspace_id",
            unique=True,
            sqlite_where=text("kind = 'embedded'"),
            postgresql_where=text("kind = 'embedded'"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(16))
    os: Mapped[str] = mapped_column(String(80), default="")
    version: Mapped[str] = mapped_column(String(32), default="")
    token_digest: Mapped[str | None] = mapped_column(String(64), unique=True)
    """What the other side signs in with when it calls this server."""
    session_id: Mapped[uuid.UUID | None]
    """The run of the runner that is connected; another one means it was restarted."""
    peer_secret_sealed: Mapped[str | None] = mapped_column(Text)
    """The key made from the token when it was paired, for messages that come without HTTPS."""
    protocol: Mapped[int | None]
    """What its ThingPrism speaks. Another than ours: it cannot work before both are the same version."""
    clock_ahead: Mapped[int] = mapped_column(default=0, server_default="0")
    """By how many seconds its clock is wrong, in whole minutes; 0: right, or never told."""

    tools: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    """What the last scan found: ``{provider, mode, version, path}``."""
    tool_paths: Mapped[dict[str, str]] = mapped_column(JSON, default=dict)
    """Provider id -> program chosen by the user because the scan did not find it."""
    terminals: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    sign_ins: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    """Sign-ins that were already there: ``{provider, email, plan, identity_hint}``, no tokens."""

    addresses: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    """Where the computer can be reached: ``{kind, address}``."""
    routes: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    """What the last try of each way gave: ``{kind, latency_ms, reason}``."""
    route: Mapped[str | None] = mapped_column(String(16))
    """The way in use."""

    owner_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    """Whose computer it is. None: the server's own (``embedded``)."""
    access: Mapped[str] = mapped_column(String(16), default="owner")
    """``owner``: only its owner may use it; others see its name. ``workspace``: every member may, within
    their role. Only the owner may widen it; the server's own computer is the workspace's."""

    leaving_at: Mapped[datetime | None]
    """Its owner has left the workspace. It only takes what still has to come off, see ``leaving.py``."""

    allow_view: Mapped[bool] = mapped_column(default=True)
    allow_run: Mapped[bool] = mapped_column(default=True)
    allow_manage: Mapped[bool] = mapped_column(default=False)
    """For a peer: what it may do here. For a runner: what may be done on it, as its owner decided."""
    granted: Mapped[dict[str, bool]] = mapped_column(JSON, default=dict)
    """For a peer: what we may do there, as it told us. It checks for itself all the same."""

    keep_awake: Mapped[bool] = mapped_column(default=True, server_default=text("true"))
    """Whether it stays awake while a window works there. Never on battery."""
    awake: Mapped[str | None] = mapped_column(String(16))
    """What it says about that itself (``runner/awake.py``)."""

    last_seen_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)

    @property
    def label(self) -> str:
        """Its name in a sentence. The server's own computer has none until somebody gives it one: then it
        is "this server", in the language of whoever reads it."""
        return self.name or word("this_server")


class DeviceCustomTool(Timestamped, Base):
    """A tool its owner added by a command. See ``custom.py``."""

    __tablename__ = "device_custom_tools"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    """Part of the provider id, ``custom:<id>``."""
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(40))
    command: Mapped[str] = mapped_column(String(1000))
    home_variable: Mapped[str | None] = mapped_column(String(80))
    path: Mapped[str] = mapped_column(String(1024), default="")
    """Where the computer found the program."""
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class DevicePackage(Base):
    """An official tool that is being installed or upgraded on a computer, and how it ended. One per tool.
    See ``packages.py``."""

    __tablename__ = "device_packages"

    device_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True
    )
    provider: Mapped[str] = mapped_column(String(40), primary_key=True)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    action: Mapped[str] = mapped_column(String(8))
    """``install`` or ``upgrade``."""
    state: Mapped[str] = mapped_column(String(8))
    """``running``, ``done`` or ``failed``."""
    reason: Mapped[Reason | None]
    output: Mapped[str] = mapped_column(Text, default="")
    """The last of what the installer wrote, without secrets."""
    version: Mapped[str | None] = mapped_column(String(80))
    """What is there since. While an upgrade goes on, what was there before."""
    trace_id: Mapped[str | None] = mapped_column(String(32))
    started_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    started_at: Mapped[datetime]
    ended_at: Mapped[datetime | None]


class NewestTool(Base):
    """The newest version of an official tool there is anywhere, for all workspaces. See ``newest.py``."""

    __tablename__ = "newest_tools"

    provider: Mapped[str] = mapped_column(String(40), primary_key=True)
    version: Mapped[str | None] = mapped_column(String(80))
    """``None``: it was asked for and is not known."""
    asked_at: Mapped[datetime]


class DevicePairing(Timestamped, Base):
    """A code shown on this computer for another one to connect with. Works once, for a short time."""

    __tablename__ = "device_pairings"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    code_digest: Mapped[str] = mapped_column(String(64), unique=True)
    """The fingerprint by which a computer names the code."""
    key_sealed: Mapped[str] = mapped_column(Text, default="")
    """The key for the answer, made from the code. Empty once it was used."""
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    device_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))


class DeviceCommand(Timestamped, Base):
    """Something a computer was asked to do. The payload may hold a proxy password: it is sealed."""

    __tablename__ = "device_commands"
    __table_args__ = (Index("ix_device_commands_device_id_state", "device_id", "state"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(32))
    ref: Mapped[str | None] = mapped_column(String(64), index=True)
    """What it is about (an instance, a sign-in); handed back with the result."""
    trace_id: Mapped[str | None] = mapped_column(String(64))
    origin_device_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    """Set when a paired computer asks this one to do something, and not a member here."""
    origin_command_id: Mapped[uuid.UUID | None]
    answers: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    """For such a command: results the other computer has not fetched yet."""
    payload_sealed: Mapped[str] = mapped_column(Text, default="")
    state: Mapped[str] = mapped_column(String(16), default="queued")
    """``queued``, ``sent``, ``done``, ``failed`` or ``expired``."""
    expires_at: Mapped[datetime]
    sent_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None] = mapped_column(index=True)
