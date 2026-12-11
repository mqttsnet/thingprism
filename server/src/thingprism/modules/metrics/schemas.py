import enum
import uuid
from datetime import datetime

from pydantic import BaseModel, Field


class Metric(enum.StrEnum):
    VIEWS = "views"
    LIKES = "likes"
    COMMENTS = "comments"
    SHARES = "shares"
    SAVES = "saves"


METRIC_LABELS = {
    Metric.VIEWS: "阅读/播放",
    Metric.LIKES: "点赞",
    Metric.COMMENTS: "评论",
    Metric.SHARES: "分享",
    Metric.SAVES: "收藏",
}


class Source(enum.StrEnum):
    OFFICIAL = "official"
    """Read from the platform's official API."""
    IMPORT = "import"
    """From a table a member exported from the platform and imported."""
    MANUAL = "manual"
    """Typed in by a member."""


SOURCE_LABELS = {Source.OFFICIAL: "官方接口", Source.IMPORT: "导入", Source.MANUAL: "手填"}

MAX_VALUE = 10**15


class MetricValues(BaseModel):
    """Values to record; a metric left empty is not recorded (and not set to zero)."""

    views: int | None = Field(default=None, ge=0, le=MAX_VALUE)
    likes: int | None = Field(default=None, ge=0, le=MAX_VALUE)
    comments: int | None = Field(default=None, ge=0, le=MAX_VALUE)
    shares: int | None = Field(default=None, ge=0, le=MAX_VALUE)
    saves: int | None = Field(default=None, ge=0, le=MAX_VALUE)

    def present(self) -> dict[Metric, int]:
        return {m: v for m in Metric if (v := getattr(self, m.value)) is not None}


class MetricPoint(BaseModel):
    """The latest value of one metric of one post, and where it came from."""

    metric: Metric
    value: int
    source: Source
    observed_at: datetime


class MetricSum(BaseModel):
    """One metric over several posts (or one): the sum of each post's latest value. Posts without
    a value for it are left out, not counted as zero; ``value`` is None when no post has one."""

    metric: Metric
    label: str
    value: int | None
    posts: int
    """Posts with a value: the sample size."""
    sources: list[Source]
    latest_at: datetime | None
    """The newest observation among them."""


class MetricRecord(BaseModel):
    metric: Metric
    value: int
    source: Source
    observed_at: datetime
    actor_name: str | None
    created_at: datetime


class JobMetrics(BaseModel):
    job_id: uuid.UUID
    platform: str
    post_id: str | None
    latest: list[MetricPoint]
    history: list[MetricRecord]
    """Newest first, at most 200."""
    reads: list[Metric]
    """Metrics the platform's official API gives; empty when it is not connected."""
    can_refresh: bool
    """The official API can be asked now (the post has an ID on the platform)."""
    next_pull_at: datetime | None
    last_pull_at: datetime | None
    last_error: str | None
    can_edit: bool


class ManualIn(BaseModel):
    values: MetricValues
    observed_at: datetime | None = None
    """When the values were true (timezone-aware); empty means now."""


class ImportRow(BaseModel):
    line: int = Field(ge=1)
    """The row's number in the pasted table, echoed back."""
    job_id: uuid.UUID | None = None
    """The publish job this row belongs to, when a member chose it."""
    link: str | None = Field(default=None, max_length=2048)
    post_id: str | None = Field(default=None, max_length=512)
    platform: str | None = Field(default=None, max_length=32)
    account: str | None = Field(default=None, max_length=80)
    title: str | None = Field(default=None, max_length=200)
    observed_at: datetime | None = None
    """When the platform's numbers were taken; empty means the time of the import."""
    values: MetricValues


class ImportIn(BaseModel):
    rows: list[ImportRow] = Field(min_length=1, max_length=500)
    dry_run: bool = False
    """Only match and report; write nothing."""


class RowStatus(enum.StrEnum):
    MATCHED = "matched"
    """Dry run: matched one job; this is what would be written."""
    WRITTEN = "written"
    UNCHANGED = "unchanged"
    """Matched, but every value was imported before."""
    AMBIGUOUS = "ambiguous"
    """Several jobs fit, or one was found by title only: a member chooses. Nothing written."""
    UNMATCHED = "unmatched"
    FORBIDDEN = "forbidden"
    INVALID = "invalid"


class PostBrief(BaseModel):
    job_id: uuid.UUID
    platform: str
    account_id: uuid.UUID | None
    account_name: str
    work_id: uuid.UUID | None
    title: str
    finished_at: datetime | None
    receipt_url: str | None
    post_id: str | None
    can_act: bool


class ImportRowResult(BaseModel):
    line: int
    status: RowStatus
    message: str
    matched_by: str | None
    """``job`` (chosen by a member), ``post_id``, ``link`` or ``title`` (candidates only)."""
    job: PostBrief | None
    candidates: list[PostBrief]
    written: int
    unchanged: int


class ImportResult(BaseModel):
    dry_run: bool
    rows: list[ImportRowResult]
    written: int
    """Values written."""
    posts: int
    """Rows that wrote at least one value (or would, in a dry run)."""
    unchanged: int
    """Rows with nothing new."""
    ambiguous: int
    unmatched: int
    forbidden: int
    invalid: int


class PullTask(BaseModel):
    """One post whose metrics the server reads from the platform now."""

    job_id: uuid.UUID
    workspace_id: uuid.UUID
    account_id: uuid.UUID | None
    platform: str
    post_id: str
    published_at: datetime
