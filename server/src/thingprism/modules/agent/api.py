import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.workspace.schemas import Feature, Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role, requires_feature

from . import service
from .runner import AgentRunner
from .schemas import (
    Decision,
    FollowUp,
    ScheduleIn,
    ScheduleOut,
    TaskCreate,
    TaskDetail,
    TaskPage,
    TaskStatus,
    TemplateOut,
    ToolInfo,
)

router = APIRouter(
    dependencies=[Depends(requires_feature(Feature.AI))],
    prefix="/api/workspaces/{workspace_id}/agent",
    tags=["agent"],
    responses=ERROR_RESPONSES,
)
Viewer = Annotated[WorkspaceContext, Depends(require_role(Role.VIEWER))]
Editor = Annotated[WorkspaceContext, Depends(require_role(Role.EDITOR))]


def secret_box(request: Request) -> SecretBox:
    return request.app.state.secret_box


def runner(request: Request) -> AgentRunner:
    return request.app.state.agent_runner


Box = Annotated[SecretBox, Depends(secret_box)]
Run = Annotated[AgentRunner, Depends(runner)]


def _kick(session: Session, run: AgentRunner) -> None:
    """The worker reads the task row, so it looks only after the request's transaction commits."""
    session.commit()
    run.kick()


@router.get("/templates", operation_id="listAgentTemplates")
def list_templates(ctx: Viewer) -> list[TemplateOut]:
    return service.templates()


@router.get("/tools", operation_id="listAgentTools")
def list_tools(ctx: Viewer) -> list[ToolInfo]:
    """Every tool, with the role it needs (the same tools are offered over MCP)."""
    return service.tool_infos(ctx)


@router.get("/tasks", operation_id="listAgentTasks")
def list_tasks(
    ctx: Viewer,
    session: DB,
    mine: bool = True,
    status_: Annotated[list[TaskStatus] | None, Query(alias="status")] = None,
    schedule_id: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TaskPage:
    """The member's tasks, newest first. Admins can see everyone's with ``mine=false``."""
    return service.list_tasks(
        session, ctx, mine=mine, status=status_, schedule_id=schedule_id, limit=limit, offset=offset
    )


@router.get("/waiting", operation_id="countAgentWaiting")
def count_waiting(ctx: Viewer, session: DB) -> int:
    """Steps waiting for this member's decision."""
    return service.waiting_total(session, ctx)


@router.post("/tasks", operation_id="createAgentTask", status_code=status.HTTP_201_CREATED)
def create_task(ctx: Editor, session: DB, data: TaskCreate, box: Box, run: Run) -> TaskDetail:
    task = service.create_task(session, ctx, data, box)
    _kick(session, run)
    return task


@router.get("/tasks/{task_id}", operation_id="getAgentTask")
def get_task(ctx: Viewer, session: DB, task_id: uuid.UUID) -> TaskDetail:
    return service.get_task(session, ctx, task_id)


@router.post("/tasks/{task_id}/stop", operation_id="stopAgentTask")
def stop_task(ctx: Editor, session: DB, task_id: uuid.UUID) -> TaskDetail:
    return service.stop_task(session, ctx, task_id)


@router.post("/tasks/{task_id}/messages", operation_id="continueAgentTask")
def continue_task(ctx: Editor, session: DB, task_id: uuid.UUID, data: FollowUp, run: Run) -> TaskDetail:
    task = service.follow_up(session, ctx, task_id, data)
    _kick(session, run)
    return task


@router.post("/tasks/{task_id}/steps/{step_id}/decision", operation_id="decideAgentStep")
def decide(
    ctx: Editor, session: DB, task_id: uuid.UUID, step_id: uuid.UUID, data: Decision, run: Run
) -> TaskDetail:
    task = service.decide(session, ctx, task_id, step_id, data, run.deps)
    _kick(session, run)
    return task


@router.delete("/tasks/{task_id}", operation_id="deleteAgentTask", status_code=status.HTTP_204_NO_CONTENT)
def delete_task(ctx: Editor, session: DB, task_id: uuid.UUID) -> None:
    service.delete_task(session, ctx, task_id)


@router.get("/schedules", operation_id="listAgentSchedules")
def list_schedules(ctx: Viewer, session: DB) -> list[ScheduleOut]:
    return service.list_schedules(session, ctx)


@router.post("/schedules", operation_id="createAgentSchedule", status_code=status.HTTP_201_CREATED)
def create_schedule(ctx: Editor, session: DB, data: ScheduleIn, box: Box) -> ScheduleOut:
    return service.create_schedule(session, ctx, data, box)


@router.put("/schedules/{schedule_id}", operation_id="updateAgentSchedule")
def update_schedule(
    ctx: Editor, session: DB, schedule_id: uuid.UUID, data: ScheduleIn, box: Box
) -> ScheduleOut:
    return service.update_schedule(session, ctx, schedule_id, data, box)


@router.delete(
    "/schedules/{schedule_id}", operation_id="deleteAgentSchedule", status_code=status.HTTP_204_NO_CONTENT
)
def delete_schedule(ctx: Editor, session: DB, schedule_id: uuid.UUID) -> None:
    service.delete_schedule(session, ctx, schedule_id)


@router.post("/schedules/{schedule_id}/run", operation_id="runAgentSchedule")
def run_schedule(ctx: Editor, session: DB, schedule_id: uuid.UUID, box: Box, run: Run) -> TaskDetail:
    """Start the schedule's task now, without waiting for its time."""
    task = service.run_schedule_now(session, ctx, schedule_id, box)
    _kick(session, run)
    return task
