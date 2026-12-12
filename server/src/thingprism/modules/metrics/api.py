import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.channels import service as channels
from thingprism.modules.workspace.schemas import Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role, requires_feature

from . import service
from .schemas import ImportIn, ImportResult, JobMetrics, ManualIn

router = APIRouter(
    dependencies=[Depends(requires_feature(Feature.PUBLISHING))],
    prefix="/api/workspaces/{workspace_id}",
    tags=["metrics"],
    responses=ERROR_RESPONSES,
)
Viewer = Annotated[WorkspaceContext, Depends(require_role(Role.VIEWER))]
Operator = Annotated[WorkspaceContext, Depends(require_role(Role.OPERATOR))]


def _deps(request: Request) -> channels.Deps:
    return request.app.state.channel_deps


Deps = Annotated[channels.Deps, Depends(_deps)]


@router.get("/publish/jobs/{job_id}/metrics", operation_id="getJobMetrics")
def get_job_metrics(ctx: Viewer, session: DB, job_id: uuid.UUID) -> JobMetrics:
    """A published post's metrics: the latest value of each with its source and time, and history."""
    return service.job_metrics(session, ctx, job_id)


@router.post("/publish/jobs/{job_id}/metrics", operation_id="enterJobMetrics")
def enter_job_metrics(ctx: Operator, session: DB, job_id: uuid.UUID, data: ManualIn) -> JobMetrics:
    """Record numbers a member read on the platform. Empty fields are not recorded."""
    return service.enter(session, ctx, job_id, data)


@router.post("/publish/jobs/{job_id}/metrics/refresh", operation_id="refreshJobMetrics")
def refresh_job_metrics(ctx: Operator, session: DB, deps: Deps, job_id: uuid.UUID) -> JobMetrics:
    """Read the post's metrics from the platform's official API now (at most every 5 minutes)."""
    return channels.refresh_metrics(session, ctx, job_id, deps)


@router.post("/metrics/import", operation_id="importMetrics")
def import_metrics(ctx: Operator, session: DB, data: ImportIn) -> ImportResult:
    """Attach numbers from a table exported from the platform to published jobs. A row is written
    only when it points at exactly one job (by the job chosen, the post's ID or its link)."""
    return service.import_rows(session, ctx, data)
