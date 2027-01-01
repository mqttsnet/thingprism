import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy import event as db_events
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7
from thingprism.core.schemas import Reason


class Instance(Timestamped, Base):
    """One window of an official tool: which tool, where, with which account."""

    __tablename__ = "instances"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(80))
    provider: Mapped[str] = mapped_column(String(40))
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("devices.id", ondelete="SET NULL"), index=True
    )
    working_dir: Mapped[str] = mapped_column(String(1024))
    """Empty for a temporary window until its computer has made the folder."""
    temporary: Mapped[bool] = mapped_column(default=False)
    temporary_told_at: Mapped[datetime | None]
    """When its user was told that the folder goes soon. Without that it does not go."""
    remember: Mapped[bool] = mapped_column(default=False)
    """Its folder is to remember the account, once the window has opened there."""
    open_mode: Mapped[str] = mapped_column(String(8))
    space: Mapped[str] = mapped_column(String(8), default="new")
    """``new``, ``copy`` (of ``copy_from``, or of the original one) or ``original``."""
    copy_from: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("instances.id", ondelete="SET NULL"))

    account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))
    pool_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("pools.id", ondelete="SET NULL"))
    """Bound to an account or to a pool, never to both."""
    via: Mapped[str] = mapped_column(String(8), default="login", server_default="login")
    """``login``: somebody is signed in to the vendor. ``key``: the account is an API key. ``gateway``: the
    pool is one of the gateway's, which chooses a key for every request, so there is no account."""
    model: Mapped[str | None] = mapped_column(String(200))
    """With a key or the gateway: which model it asks for. None: as the tool does by itself."""
    small_model: Mapped[str | None] = mapped_column(String(200))
    """The same for small tasks, for a tool that has a second model for them."""
    active_account_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL"), index=True
    )
    """The account the window runs with. Changed only after a start with it has succeeded."""
    active_via: Mapped[str] = mapped_column(String(8), default="login", server_default="login")
    """``via`` of what it runs with, or ran with last: the setting may have been changed since."""
    proxy_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("proxies.id", ondelete="SET NULL"))
    """None: the account's proxy."""
    proxy_gone: Mapped[bool] = mapped_column(default=False)
    """Its own proxy was deleted. It does not start before somebody has said what it takes instead: with
    the account's, or none, it would go another way than it was set up for."""
    args: Mapped[str] = mapped_column(Text, default="")
    terminal: Mapped[str | None] = mapped_column(String(32))
    share: Mapped[bool] = mapped_column(default=True)

    state: Mapped[str] = mapped_column(String(16), default="stopped")
    screen: Mapped[bool] = mapped_column(default=False)
    """It runs in a terminal of ours: it can be seen and used from elsewhere."""
    state_since: Mapped[datetime | None] = mapped_column(default=utcnow)
    """When it came into this state."""
    activity: Mapped[str] = mapped_column(String(8), default="unknown")
    """What the tool in it does right now: ``busy``, ``waiting`` (for the user), ``idle`` or ``unknown``."""
    state_reason: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    fix: Mapped[str | None] = mapped_column(String(24))
    verified: Mapped[bool] = mapped_column(default=False)
    """The account signed in in the window was compared with the bound one."""
    conversation_id: Mapped[str | None] = mapped_column(String(128))
    trace_id: Mapped[str | None] = mapped_column(String(32))
    """The action going on or the last one, for 查看日志."""
    revision: Mapped[int] = mapped_column(default=0)
    """Counts state changes. Two actions at once: the second finds another number and is refused."""

    run_id: Mapped[uuid.UUID | None]
    """The start going on or the last one. An answer about another one comes too late."""
    switching: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    """While switching: where to (``Switching``)."""

    started_at: Mapped[datetime | None]
    last_used_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


@db_events.listens_for(Instance.state, "set")
def _state_set(row: Instance, value: str, before: Any, _event: Any) -> None:
    if value != before:
        row.state_since = utcnow()


class InstanceRun(Base):
    """One start of an instance: which account, from when to when, how it ended. Token usage is
    attributed through these rows, so they outlive the process they describe."""

    __tablename__ = "instance_runs"
    __table_args__ = (Index("ix_instance_runs_instance_id_started_at", "instance_id", "started_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    instance_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("instances.id", ondelete="CASCADE"))
    account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))
    pid: Mapped[int | None]
    process_started_at: Mapped[float | None]
    """As the system reports it, in seconds; with the pid it names one process for good."""
    conversation_id: Mapped[str | None] = mapped_column(String(128), index=True)
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    ended_at: Mapped[datetime | None]
    end_code: Mapped[str | None] = mapped_column(String(48))
    exit_code: Mapped[int | None]
    started_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    service: Mapped[dict[str, Any] | None] = mapped_column(JSON(none_as_null=True))
    """With a key or the gateway instead of a sign-in: a ``Service``. The window may be set to something
    else since, which counts from its next start."""


class Conversation(Base):
    """An earlier conversation found in a tool's files: id, title and folder, never its content."""

    __tablename__ = "conversations"
    __table_args__ = (UniqueConstraint("device_id", "provider", "external_id"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    device_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"))
    provider: Mapped[str] = mapped_column(String(40))
    external_id: Mapped[str] = mapped_column(String(128))
    title: Mapped[str] = mapped_column(String(200), default="")
    project: Mapped[str] = mapped_column(String(1024), default="")
    instance_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("instances.id", ondelete="SET NULL"))
    account_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))
    began_at: Mapped[datetime | None]
    """As its own file tells."""
    updated_at: Mapped[datetime] = mapped_column(index=True)


class ConversationMove(Base):
    """A conversation on its way to another computer, and how that ended. One for every attempt. It says
    what it is about by itself: a computer or the conversation may be taken off the lists meanwhile, and
    what has been written on the other one has to come off again all the same. See ``moving.py``."""

    __tablename__ = "conversation_moves"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    """Both computers know the attempt by it."""
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("conversations.id", ondelete="SET NULL"), index=True
    )
    provider: Mapped[str] = mapped_column(String(40))
    external_id: Mapped[str] = mapped_column(String(128))
    source_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"))
    target_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("devices.id", ondelete="SET NULL"))
    target_name: Mapped[str] = mapped_column(String(80))
    account_id: Mapped[uuid.UUID]
    """Whose turn it is there. It may be gone by then, which is looked at then."""
    folder: Mapped[str] = mapped_column(String(1024))
    """The one with the code there."""
    before: Mapped[dict[str, str | None] | None] = mapped_column(JSON)
    """What the conversation's own row said while it was here, once it says otherwise."""

    step: Mapped[str] = mapped_column(String(8), default="expect")
    """What a computer is asked for now: ``expect``, ``pack``, ``place`` or ``away``."""
    step_at: Mapped[datetime] = mapped_column(default=utcnow)
    state: Mapped[str] = mapped_column(String(8), default="running")
    """``running``, ``done`` or ``failed``."""
    reason: Mapped[Reason | None]
    """Why it failed; when it is done, why no window has opened there."""
    instance_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("instances.id", ondelete="SET NULL"))
    """The window that has opened there."""
    trace_id: Mapped[str | None] = mapped_column(String(32))
    started_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    started_at: Mapped[datetime] = mapped_column(default=utcnow)
    ended_at: Mapped[datetime | None]
