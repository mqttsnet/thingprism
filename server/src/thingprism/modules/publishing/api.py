import uuid
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import BrowserSessionOut, SessionKind
from thingprism.modules.workspace.schemas import Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role, requires_feature

from . import service
from .schemas import (
    ConfirmIn,
    JobDetail,
    JobOut,
    JobPage,
    JobRetryIn,
    JobStatus,
    PlatformPauseIn,
    PlatformPauseOut,
    PublishCheck,
    PublishCheckIn,
    PublishIn,
    PublishResult,
    PublishSummary,
    RescheduleIn,
)

router = APIRouter(
    dependencies=[Depends(requires_feature(Feature.PUBLISHING))],
    prefix="/api/workspaces/{workspace_id}/publish",
    tags=["publishing"],
    responses=ERROR_RESPONSES,
)
Viewer = Annotated[WorkspaceContext, Depends(require_role(Role.VIEWER))]
Operator = Annotated[WorkspaceContext, Depends(require_role(Role.OPERATOR))]
Admin = Annotated[WorkspaceContext, Depends(require_role(Role.ADMIN))]


@router.post("", operation_id="publish", status_code=status.HTTP_201_CREATED)
def publish(ctx: Operator, session: DB, data: PublishIn) -> PublishResult:
    """Queue platform versions on accounts. Each platform version is saved as a revision and
    frozen into a snapshot; sending the same ``request_key`` again returns the same jobs."""
    return service.enqueue(session, ctx, data)


@router.post("/check", operation_id="checkPublish")
def check(ctx: Operator, session: DB, data: PublishCheckIn) -> PublishCheck:
    """The compliance warnings a member confirms before publishing these versions to these
    accounts (``PublishIn.confirmed``). Reading it records nothing."""
    return service.check(session, ctx, data)


@router.get("/jobs", operation_id="listJobs")
def list_jobs(
    ctx: Viewer,
    session: DB,
    status_: Annotated[list[JobStatus] | None, Query(alias="status")] = None,
    attention: bool = False,
    platform: str | None = None,
    account_id: uuid.UUID | None = None,
    work_id: uuid.UUID | None = None,
    q: Annotated[str | None, Query(max_length=100)] = None,
    since: datetime | None = None,
    until: datetime | None = None,
    order: Literal["recent", "upcoming"] = "recent",
    limit: Annotated[int, Query(ge=1, le=500)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> JobPage:
    """Publish jobs. ``since``/``until`` filter on the planned time (or the queueing time)."""
    return service.list_jobs(
        session,
        ctx,
        status=status_,
        attention=attention,
        platform=platform,
        account_id=account_id,
        work_id=work_id,
        q=q,
        since=since,
        until=until,
        order=order,
        limit=limit,
        offset=offset,
    )


@router.get("/summary", operation_id="getPublishSummary")
def get_summary(ctx: Viewer, session: DB) -> PublishSummary:
    return service.summary(session, ctx)


@router.get("/jobs/{job_id}", operation_id="getJob")
def get_job(ctx: Viewer, session: DB, job_id: uuid.UUID) -> JobDetail:
    return service.get_job(session, ctx, job_id)


@router.post("/jobs/{job_id}/cancel", operation_id="cancelJob")
def cancel_job(ctx: Operator, session: DB, job_id: uuid.UUID) -> JobOut:
    return service.cancel(session, ctx, job_id)


@router.post("/jobs/{job_id}/retry", operation_id="retryJob")
def retry_job(ctx: Operator, session: DB, job_id: uuid.UUID, data: JobRetryIn) -> JobOut:
    """Queue the same snapshot again. A job that may have reached the platform needs
    ``reviewed_attempt`` (the attempt the member checked)."""
    return service.retry(session, ctx, job_id, data)


@router.post("/jobs/{job_id}/confirm", operation_id="confirmJob")
def confirm_job(ctx: Operator, session: DB, job_id: uuid.UUID, data: ConfirmIn) -> JobOut:
    """Record what the member found on the platform: published, or not."""
    return service.confirm(session, ctx, job_id, data)


@router.post("/jobs/{job_id}/reschedule", operation_id="rescheduleJob")
def reschedule_job(ctx: Operator, session: DB, job_id: uuid.UUID, data: RescheduleIn) -> JobOut:
    return service.reschedule(session, ctx, job_id, data)


@router.post("/jobs/{job_id}/finish", operation_id="finishJobByHand", status_code=status.HTTP_201_CREATED)
def finish_job(ctx: Operator, session: DB, job_id: uuid.UUID) -> BrowserSessionOut:
    """Open the account's browser on the page the runner filled in, to finish the post by hand."""
    account_id = service.waiting_for_finish(session, ctx, job_id)
    return accounts.start_session(session, ctx, account_id, SessionKind.FINISH, job_id=job_id)


@router.get("/pauses", operation_id="listPlatformPauses")
def list_pauses(ctx: Viewer, session: DB) -> list[PlatformPauseOut]:
    """Platforms whose publishing queue is paused here: their due jobs wait until it is resumed."""
    return service.list_pauses(session, ctx)


@router.put("/pauses/{platform}", operation_id="pausePlatform")
def pause_platform(ctx: Admin, session: DB, platform: str, data: PlatformPauseIn) -> PlatformPauseOut:
    """Pause a platform's publishing queue (``publishing.queues``). Jobs already running finish;
    due jobs wait. A queue also pauses by itself after repeated page changes."""
    return service.pause_platform(session, ctx, platform, data)


@router.delete("/pauses/{platform}", operation_id="resumePlatform", status_code=status.HTTP_204_NO_CONTENT)
def resume_platform(ctx: Admin, session: DB, platform: str) -> None:
    """Resume a platform's publishing queue: its due jobs start again."""
    service.resume_platform(session, ctx, platform)
