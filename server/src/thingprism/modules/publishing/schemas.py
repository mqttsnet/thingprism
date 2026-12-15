import enum
import uuid
from datetime import datetime

from pydantic import BaseModel, Field

from thingprism.runner.protocol import PostSpec


class JobStatus(enum.StrEnum):
    SCHEDULED = "scheduled"
    QUEUED = "queued"
    RUNNING = "running"
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    """Stopped where a person has to look: finish the post by hand, or check whether it went out."""
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    """Stopped before anything was submitted; safe to retry."""
    CANCELLED = "cancelled"


JOB_STATUS_LABELS = {
    JobStatus.SCHEDULED: "定时",
    JobStatus.QUEUED: "排队中",
    JobStatus.RUNNING: "执行中",
    JobStatus.AWAITING_CONFIRMATION: "待核对",
    JobStatus.SUCCEEDED: "已发布",
    JobStatus.FAILED: "失败",
    JobStatus.CANCELLED: "已取消",
}
ACTIVE = (JobStatus.SCHEDULED, JobStatus.QUEUED, JobStatus.RUNNING, JobStatus.AWAITING_CONFIRMATION)


class Phase(enum.StrEnum):
    """How far an attempt got. Anything past ``ready`` needs a member's review before a retry (R4)."""

    READY = "ready"
    """Nothing submitted."""
    SUBMITTING = "submitting"
    """The submit button may have been clicked."""
    MANUAL = "manual"
    """Filled in and handed to a person to submit on the platform."""
    UNKNOWN = "unknown"
    """Interrupted while running; the outcome is not known."""
    CONFIRMED = "confirmed"


REVIEW_PHASES = (Phase.SUBMITTING, Phase.MANUAL, Phase.UNKNOWN)


class PublishMode(enum.StrEnum):
    """Who clicks the platform's final publish button."""

    AUTO = "auto"
    """The runner fills the post in and publishes it."""
    SEMI = "semi"
    """The runner fills the post in and stops before publishing. The page is left open for a member,
    who checks it, publishes it on the platform and then marks the job published."""


PUBLISH_MODE_LABELS = {PublishMode.AUTO: "自动发布", PublishMode.SEMI: "半自动"}
SEMI_READY_LABEL = "待你发布"
"""The status label of a semi-automatic job that is filled in and waiting for the member."""


class JobReason(enum.StrEnum):
    """Why a job's last attempt stopped, when it is a reason people look for across jobs."""

    PAGE_CHANGED = "page_changed"
    """The platform's publishing page was not what the adapter knows (``reason_step`` says where).
    Nothing was sent."""


class PauseReason(enum.StrEnum):
    """Why a platform's publishing queue is paused."""

    PAGE_CHANGED = "page_changed"
    """By itself: the platform's page changed for several accounts in a short while."""
    MANUAL = "manual"
    """By an admin."""


class PublishItem(BaseModel):
    variant_id: uuid.UUID
    account_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)


class PublishIn(BaseModel):
    request_key: str = Field(min_length=8, max_length=128, pattern=r"^[A-Za-z0-9_\-:.]+$")
    """Chosen by the client for this submission. Sending the same key again returns the same jobs."""
    items: list[PublishItem] = Field(min_length=1, max_length=50)
    start_at: datetime | None = None
    """Publish at this time (timezone-aware); empty means now."""
    interval_minutes: int = Field(default=0, ge=0, le=1440)
    """Spread the jobs: each one starts this many minutes after the one before."""
    mode: PublishMode = PublishMode.AUTO
    """``semi``: fill the posts in and leave publishing to a member. Not for official-API accounts."""
    confirmed: list[str] = Field(default_factory=list, max_length=20)
    """Compliance warnings the member checked and accepted, by code. A submission with a warning
    not listed here is refused with ``needs_confirmation`` and the warnings in its details."""


class Confirmation(BaseModel):
    """A compliance warning on one platform version that has to be confirmed before publishing."""

    variant_id: uuid.UUID
    platform: str
    title: str
    code: str
    message: str


class PublishCheckIn(BaseModel):
    items: list[PublishItem] = Field(min_length=1, max_length=50)


class PublishCheck(BaseModel):
    """What a member confirms before these platform versions go to these accounts."""

    confirmations: list[Confirmation]


class JobOut(BaseModel):
    id: uuid.UUID
    batch_id: uuid.UUID
    status: JobStatus
    status_label: str
    phase: Phase
    mode: PublishMode
    platform: str
    account_id: uuid.UUID | None
    account_name: str
    work_id: uuid.UUID | None
    work_title: str
    document_id: uuid.UUID | None
    title: str
    thumbnail_asset_id: uuid.UUID | None
    format: str
    scheduled_at: datetime | None
    created_at: datetime
    updated_at: datetime
    finished_at: datetime | None
    attempts: int
    message: str
    reason: JobReason | None
    """Why the last attempt stopped, as a code a page can show and filter by."""
    reason_step: str | None
    """For ``page_changed``: the step of the platform's page that failed (``上传入口``…)."""
    waiting: str | None
    """Why a queued job is not running yet (account not signed in, paused, runner offline…)."""
    receipt_url: str | None
    completed_by: str | None
    can_act: bool
    needs_review: bool
    """A retry has to say which attempt the member checked on the platform."""
    created_by_name: str | None


class PublishResult(BaseModel):
    batch_id: uuid.UUID
    jobs: list[JobOut]
    replayed: bool
    """The same request was sent before; these are the jobs it created then."""


class JobCounts(BaseModel):
    scheduled: int = 0
    queued: int = 0
    running: int = 0
    awaiting_confirmation: int = 0
    succeeded: int = 0
    failed: int = 0
    cancelled: int = 0


class JobPage(BaseModel):
    items: list[JobOut]
    total: int
    counts: JobCounts


class SnapshotMedia(BaseModel):
    asset_id: uuid.UUID
    name: str
    media_type: str


class SnapshotOut(BaseModel):
    id: uuid.UUID
    revision_id: uuid.UUID | None
    revision_number: int | None
    title: str
    text: str
    tags: list[str]
    format: str
    cover: SnapshotMedia | None
    images: list[SnapshotMedia]
    video: SnapshotMedia | None
    options: dict[str, str]
    price: str | None
    post_text: str
    """Title, text, topics and price as one block, to paste by hand."""


class AttemptOut(BaseModel):
    attempt_no: int
    runner_name: str | None
    phase: Phase
    outcome: str | None
    message: str
    step: str | None
    """For ``outcome=page_changed``: the step of the platform's page that failed."""
    receipt_url: str | None
    exit_ip: str | None
    started_at: datetime
    ended_at: datetime | None


class JobDetail(JobOut):
    snapshot: SnapshotOut
    attempts_detail: list[AttemptOut]


class JobRetryIn(BaseModel):
    reviewed_attempt: int | None = None
    """For a job that may have reached the platform: the attempt the member checked."""


class ConfirmIn(BaseModel):
    published: bool
    """True: it is on the platform. False: it is not (the job becomes a failure that can be retried)."""
    url: str | None = Field(default=None, max_length=2048)
    reviewed_attempt: int | None = None


class RescheduleIn(BaseModel):
    scheduled_at: datetime | None
    """None: run as soon as possible."""


class PublishSummary(BaseModel):
    counts: JobCounts
    attention: int
    """Jobs a member has to look at: awaiting confirmation, and failures of the last 7 days."""
    ready: int = 0
    """Of those awaiting confirmation: semi-automatic posts filled in and waiting to be published."""
    today_succeeded: int
    next_scheduled_at: datetime | None


class PlatformPauseIn(BaseModel):
    reason: str = Field(default="", max_length=200)
    """What the admin wrote down; empty is fine."""


class PlatformPauseOut(BaseModel):
    """A platform whose publishing queue is paused in this workspace."""

    platform: str
    platform_name: str
    reason: PauseReason
    step: str | None
    """For ``page_changed``: the step of the page that failed most recently."""
    message: str
    paused_at: datetime
    paused_by_name: str | None
    """The admin who paused it; None when it paused by itself."""
    waiting: int
    """The platform's queued and scheduled jobs, which start once it is resumed."""


class JobFact(BaseModel):
    """A job as statistics see it (modules/insights): no content, only what happened."""

    id: uuid.UUID
    work_id: uuid.UUID | None
    work_title: str
    """The work's title when it was queued."""
    document_id: uuid.UUID | None
    """The platform version (variant document) the job was queued from."""
    account_id: uuid.UUID | None
    account_name: str
    platform: str
    status: JobStatus
    completed_by: str | None
    """``platform`` (its receipt) or ``user`` (a member recorded it); set on succeeded jobs."""
    message: str
    created_at: datetime
    finished_at: datetime | None


class PostRef(BaseModel):
    """A job as the metrics module sees it: which post on which account, and how to recognise it."""

    job_id: uuid.UUID
    workspace_id: uuid.UUID
    platform: str
    account_id: uuid.UUID | None
    account_name: str
    work_id: uuid.UUID | None
    work_title: str
    document_id: uuid.UUID | None
    title: str
    status: JobStatus
    post_id: str | None
    post_url: str | None
    receipt_url: str | None
    finished_at: datetime | None


class AttemptFact(BaseModel):
    job_id: uuid.UUID
    account_id: uuid.UUID | None
    platform: str
    outcome: str
    message: str
    ended_at: datetime


class HistoryIn(BaseModel):
    """A job from another system (modules/legacy), recorded as it ended. It is never run."""

    batch_key: str
    """Jobs sent together share a key; it becomes a stable batch id."""
    position: int = 0
    work_title: str
    account_id: uuid.UUID | None
    account_name: str
    platform: str
    format: str
    title: str
    text: str
    cover_asset_id: uuid.UUID | None = None
    image_asset_ids: list[uuid.UUID] = Field(default_factory=list)
    video_asset_id: uuid.UUID | None = None
    options: dict[str, str] = Field(default_factory=dict)
    price: str | None = None
    status: JobStatus
    """Only succeeded, failed, cancelled or awaiting_confirmation."""
    phase: Phase = Phase.READY
    completed_by: str | None = None
    message: str = ""
    scheduled_at: datetime | None = None
    attempts: int = 0
    created_at: datetime
    updated_at: datetime


class OfficialTask(BaseModel):
    """A job the server publishes itself through the platform's official API (no runner)."""

    job_id: uuid.UUID
    attempt_id: uuid.UUID
    attempt_no: int
    platform: str
    account_id: uuid.UUID
    workspace_id: uuid.UUID
    post: PostSpec
