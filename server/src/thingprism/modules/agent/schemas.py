import enum
import re
import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from thingprism.modules.workspace.schemas import Role


class TaskStatus(enum.StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING = "waiting"
    """A step waits for a member to approve or decline it."""
    DONE = "done"
    FAILED = "failed"
    STOPPED = "stopped"


ACTIVE = frozenset({TaskStatus.QUEUED, TaskStatus.RUNNING, TaskStatus.WAITING})

TASK_STATUS_LABELS = {
    TaskStatus.QUEUED: "排队中",
    TaskStatus.RUNNING: "进行中",
    TaskStatus.WAITING: "等你确认",
    TaskStatus.DONE: "已完成",
    TaskStatus.FAILED: "出错",
    TaskStatus.STOPPED: "已停止",
}


class StepKind(enum.StrEnum):
    USER = "user"
    THOUGHT = "thought"
    """Text the model wrote before calling tools."""
    ANSWER = "answer"
    TOOL = "tool"
    MODEL = "model"
    """One request to the model, with its tokens and timing. Part of the trace, not of the task page:
    ``TaskDetail.steps`` leaves these out."""


class StepStatus(enum.StrEnum):
    QUEUED = "queued"
    WAITING = "waiting"
    APPROVED = "approved"
    DECLINED = "declined"
    DONE = "done"
    FAILED = "failed"
    REJECTED = "rejected"
    """Declined by a member; the model was told."""
    CANCELLED = "cancelled"
    """The task stopped before the call ran."""


class Risk(enum.StrEnum):
    READ = "read"
    """Looks at the workspace; changes nothing."""
    WRITE = "write"
    """Changes something inside ThingPrism: new works, platform versions, suggestions, notes, account tags."""
    PUBLISH = "publish"
    """Acts on a platform: publishes, retries, cancels or moves a post."""


RISK_LABELS = {Risk.READ: "查看", Risk.WRITE: "修改", Risk.PUBLISH: "发布"}


class TaskSource(enum.StrEnum):
    """Where a task came from."""

    APP = "app"
    """A member gave the goal in ThingPrism."""
    SCHEDULE = "schedule"
    MCP = "mcp"
    """The changes an MCP client made with one access token on one day, and the calls waiting for a
    member to approve them. No model runs it and it takes no follow-up."""


TASK_SOURCE_LABELS = {TaskSource.APP: "AI 助手", TaskSource.SCHEDULE: "定时任务", TaskSource.MCP: "MCP"}


class Approval(enum.StrEnum):
    PUBLISH = "publish"
    """Publishing waits for a member; everything else runs by itself."""
    WRITE = "write"
    """Every change waits for a member."""


class Repeat(enum.StrEnum):
    DAILY = "daily"
    WEEKDAYS = "weekdays"
    WEEKLY = "weekly"


class Mention(BaseModel):
    """Something the member pointed the agent at with ``@``."""

    type: Literal["work", "variant", "account"]
    id: uuid.UUID
    label: str = Field(default="", max_length=200)


_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def _timezone(value: str) -> str:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError("无法识别的时区") from None
    return value


class TaskCreate(BaseModel):
    goal: str = Field(min_length=1, max_length=4000)
    template: str | None = Field(default=None, max_length=40)
    mentions: list[Mention] = Field(default_factory=list, max_length=20)
    approval: Approval = Approval.PUBLISH
    provider_id: uuid.UUID | None = None
    model: str | None = Field(default=None, max_length=200)
    timezone: str = Field(default="Asia/Shanghai", max_length=64)
    request_id: uuid.UUID
    """Chosen by the client; sending the same request again returns the same task."""

    _tz = field_validator("timezone")(_timezone)


class FollowUp(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class Decision(BaseModel):
    approve: bool
    note: str = Field(default="", max_length=500)


class StepOut(BaseModel):
    id: uuid.UUID
    seq: int
    kind: StepKind
    text: str
    tool: str | None
    tool_title: str | None
    risk: Risk | None
    arguments: dict[str, Any] | None
    summary: str
    status: StepStatus
    output: dict[str, Any] | None
    error: str | None
    decided_by_name: str | None
    decided_at: datetime | None
    note: str | None
    created_at: datetime
    finished_at: datetime | None
    duration_ms: int | None
    """How long a tool call took to run (waiting for a decision not counted)."""


class TaskUsage(BaseModel):
    """Tokens of all the task's model requests together. Input counts cached input; output counts
    reasoning."""

    model_calls: int
    input_tokens: int
    output_tokens: int
    cached_input_tokens: int
    reasoning_tokens: int


class TaskSummary(BaseModel):
    id: uuid.UUID
    title: str
    status: TaskStatus
    status_label: str
    template: str | None
    approval: Approval
    source: TaskSource
    schedule_id: uuid.UUID | None
    schedule_name: str | None
    created_by: uuid.UUID
    created_by_name: str
    provider_name: str
    model: str
    tool_calls: int
    waiting: int
    """Steps waiting for a decision."""
    error_message: str | None
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None


class TaskDetail(TaskSummary):
    goal: str
    mentions: list[Mention]
    result: str
    stop_requested: bool
    can_decide: bool
    """The current member may approve or decline waiting steps."""
    usage: TaskUsage | None
    steps: list[StepOut]


class TaskPage(BaseModel):
    items: list[TaskSummary]
    total: int


class TemplateOut(BaseModel):
    key: str
    name: str
    description: str
    goal: str
    """Filled into the goal box; text in 【】 is for the member to replace."""
    needs: Literal["work", "account"] | None
    """Works best with an ``@`` mention of this kind."""
    approval: Approval


class ToolInfo(BaseModel):
    name: str
    title: str
    description: str
    risk: Risk
    risk_label: str
    min_role: Role
    parameters: dict[str, Any]


class ScheduleIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    goal: str = Field(min_length=1, max_length=4000)
    template: str | None = Field(default=None, max_length=40)
    mentions: list[Mention] = Field(default_factory=list, max_length=20)
    approval: Approval = Approval.PUBLISH
    provider_id: uuid.UUID | None = None
    model: str | None = Field(default=None, max_length=200)
    repeat: Repeat = Repeat.DAILY
    weekday: int = Field(default=0, ge=0, le=6)
    time: str = "09:00"
    timezone: str = Field(default="Asia/Shanghai", max_length=64)
    enabled: bool = True

    _tz = field_validator("timezone")(_timezone)

    @field_validator("time")
    @classmethod
    def _time(cls, value: str) -> str:
        if not _TIME.match(value):
            raise ValueError("时间格式应为 HH:MM，例如 09:00")
        return value


class ScheduleOut(BaseModel):
    id: uuid.UUID
    name: str
    goal: str
    template: str | None
    mentions: list[Mention]
    approval: Approval
    provider_id: uuid.UUID | None
    model: str | None
    repeat: Repeat
    weekday: int
    time: str
    timezone: str
    enabled: bool
    next_run_at: datetime | None
    last_run_at: datetime | None
    last_task_id: uuid.UUID | None
    last_task_status: TaskStatus | None
    created_by: uuid.UUID
    created_by_name: str
    created_at: datetime


class ToolResult(BaseModel):
    """A tool call made by an MCP client. A call that waits for a member is ``ok`` with an output whose
    ``status`` is ``waiting_approval``."""

    ok: bool
    output: dict[str, Any] | None = None
    error: str | None = None
