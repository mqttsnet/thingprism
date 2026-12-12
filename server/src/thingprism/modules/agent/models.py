import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from thingprism.core.db import Base, Timestamped, utcnow
from thingprism.core.ids import uuid7


class AgentTask(Timestamped, Base):
    """A goal a member gave the agent. The agent works through ThingPrism's own tools, one model
    turn at a time; ``transcript`` is the conversation with the model (provider-neutral, see
    ``integrations.llm.tools``), so a task can wait for an approval, survive a restart and take a
    follow-up."""

    __tablename__ = "agent_tasks"
    __table_args__ = (
        UniqueConstraint("workspace_id", "request_id"),
        Index("ix_agent_tasks_workspace_id_created_at", "workspace_id", "created_at"),
        Index("ix_agent_tasks_status", "status"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    request_id: Mapped[uuid.UUID | None]
    schedule_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("agent_schedules.id", ondelete="SET NULL"), index=True
    )
    source: Mapped[str] = mapped_column(String(16), default="app", server_default="app")
    """``app``, ``schedule`` or ``mcp`` (``schemas.TaskSource``)."""
    source_ref: Mapped[uuid.UUID | None]
    """For ``mcp``: the access token the client used."""
    title: Mapped[str] = mapped_column(String(120))
    goal: Mapped[str] = mapped_column(Text)
    template: Mapped[str | None] = mapped_column(String(40))
    mentions: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    approval: Mapped[str] = mapped_column(String(16))
    """``publish``: only actions on platforms wait for a member; ``write``: every change waits."""
    timezone: Mapped[str] = mapped_column(String(64), default="UTC")
    provider_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai_providers.id", ondelete="SET NULL"))
    provider_name: Mapped[str] = mapped_column(String(80), default="")
    model: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(16))
    stop_requested: Mapped[bool] = mapped_column(default=False)
    transcript: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    tool_calls: Mapped[int] = mapped_column(default=0)
    published: Mapped[int] = mapped_column(default=0)
    """Publish targets (account × post) this task created, against ``MAX_PUBLISH_TARGETS``."""
    usage: Mapped[dict[str, int] | None] = mapped_column(JSON)
    """Tokens of all model requests together, and how many requests (``model_calls``)."""
    result: Mapped[str] = mapped_column(Text, default="")
    error_code: Mapped[str | None] = mapped_column(String(40))
    error_message: Mapped[str | None] = mapped_column(String(500))
    heartbeat_at: Mapped[datetime | None]
    started_at: Mapped[datetime | None]
    finished_at: Mapped[datetime | None]
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)


class AgentStep(Timestamped, Base):
    """One thing the agent said or did, in order: a message, a tool call and its result, or a
    member's follow-up. Tool calls that change something may wait for a member's decision."""

    __tablename__ = "agent_steps"
    __table_args__ = (Index("ix_agent_steps_task_id_seq", "task_id", "seq"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workspaces.id", ondelete="CASCADE"))
    task_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("agent_tasks.id", ondelete="CASCADE"))
    seq: Mapped[int]
    kind: Mapped[str] = mapped_column(String(16))
    """``user``, ``thought``, ``answer``, ``tool`` or ``model`` (one request to the model)."""
    parent_step_id: Mapped[uuid.UUID | None]
    """The model request that produced this thought, answer or tool call, so the steps form the run's
    trace. No foreign key: a task's steps are deleted together."""
    text: Mapped[str] = mapped_column(Text, default="")
    tool: Mapped[str | None] = mapped_column(String(60))
    call_id: Mapped[str | None] = mapped_column(String(120))
    arguments: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    risk: Mapped[str | None] = mapped_column(String(16))
    summary: Mapped[str] = mapped_column(String(500), default="")
    """What the call does, in words, for the approval card and the log."""
    status: Mapped[str] = mapped_column(String(16), default="done")
    output: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(String(500))
    answered: Mapped[bool] = mapped_column(default=True)
    """The model has been given this call's result."""
    decided_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_at: Mapped[datetime | None]
    note: Mapped[str | None] = mapped_column(String(500))
    finished_at: Mapped[datetime | None]
    duration_ms: Mapped[int | None]
    """How long the model request or the tool call took (waiting for a decision not counted)."""
    model: Mapped[str | None] = mapped_column(String(200))
    """For a model request: the model asked."""
    usage: Mapped[dict[str, int] | None] = mapped_column(JSON)
    """For a model request: its tokens (``integrations.llm.tools.Usage``)."""


class AgentSchedule(Timestamped, Base):
    """A goal the agent works on by itself at set times (every day, on weekdays, or once a week)."""

    __tablename__ = "agent_schedules"
    __table_args__ = (Index("ix_agent_schedules_enabled_next_run_at", "enabled", "next_run_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    workspace_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("workspaces.id", ondelete="CASCADE"), index=True
    )
    created_by: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(80))
    goal: Mapped[str] = mapped_column(Text)
    template: Mapped[str | None] = mapped_column(String(40))
    mentions: Mapped[list[dict[str, Any]]] = mapped_column(JSON, default=list)
    approval: Mapped[str] = mapped_column(String(16))
    provider_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("ai_providers.id", ondelete="SET NULL"))
    model: Mapped[str | None] = mapped_column(String(200))
    repeat: Mapped[str] = mapped_column(String(16))
    """``daily``, ``weekdays`` or ``weekly``."""
    weekday: Mapped[int] = mapped_column(default=0)
    """For ``weekly``: 0 is Monday."""
    time: Mapped[str] = mapped_column(String(5))
    """``HH:MM`` in ``timezone``."""
    timezone: Mapped[str] = mapped_column(String(64))
    enabled: Mapped[bool] = mapped_column(default=True)
    next_run_at: Mapped[datetime | None]
    last_run_at: Mapped[datetime | None]
    last_task_id: Mapped[uuid.UUID | None]
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
