import uuid
from datetime import date, datetime

from pydantic import BaseModel

from thingprism.modules.metrics.schemas import MetricSum


class InsightTotals(BaseModel):
    works: int
    """Works with at least one job in the period."""
    jobs: int
    published: int
    """The platform showed that the post is published."""
    in_review: int
    """The platform showed that the post was submitted for its review."""
    confirmed: int
    """A member recorded the post as published; the platform gave no receipt."""
    failed: int
    attention: int
    """Waiting for a person: finish the post by hand, or check whether it went out."""
    pending: int
    """Scheduled, queued or running."""
    cancelled: int


class DayCount(BaseModel):
    day: date
    """In the time zone of the request (``tz_offset``)."""
    platform: str
    published: int
    """Jobs that ended as published, in review or confirmed by a member on that day."""


class PostMetrics(BaseModel):
    """One published post (job) of a platform version, on one account."""

    job_id: uuid.UUID
    account_id: uuid.UUID | None
    account_name: str
    finished_at: datetime | None
    metrics: list[MetricSum]


class VariantMetrics(BaseModel):
    """A work's platform version: its posts' metrics summed, and each post (account)."""

    document_id: uuid.UUID | None
    platform: str
    metrics: list[MetricSum]
    posts: list[PostMetrics]


class WorkInsight(BaseModel):
    work_id: uuid.UUID | None
    """None when the work has been deleted since."""
    title: str
    platforms: list[str]
    accounts: int
    jobs: int
    succeeded: int
    failed: int
    attention: int
    pending: int
    last_at: datetime
    published: int
    """Posts out on a platform (succeeded jobs): what metrics can exist for."""
    metrics: list[MetricSum]
    variants: list[VariantMetrics]
    """Published posts per platform version, newest first."""


class AccountInsight(BaseModel):
    account_id: uuid.UUID
    name: str
    platform: str
    status_label: str
    paused: bool
    jobs: int
    succeeded: int
    failed: int
    attention: int
    last_published_at: datetime | None
    last_problem: str | None
    """What went wrong last (label and message), if anything went wrong in the period."""
    last_problem_at: datetime | None
    metrics: list[MetricSum]


class ProblemCount(BaseModel):
    outcome: str
    label: str
    hint: str
    """What it usually means and what to do."""
    count: int
    """Attempts that ended this way."""
    accounts: int


class InsightsOut(BaseModel):
    since: datetime
    until: datetime
    totals: InsightTotals
    daily: list[DayCount]
    works: list[WorkInsight]
    """Most recently active first, at most 100."""
    accounts: list[AccountInsight]
    """Every account (matching the filters), busiest first; idle ones included."""
    problems: list[ProblemCount]
    metrics: list[MetricSum]
    """Platform metrics over the period's published posts; each says how many posts have a value."""
    metric_posts: int
    """Published posts in the period."""
    truncated: bool
    """The period had more jobs than one request reads; counts cover the most recent ones."""
