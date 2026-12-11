"""Tools only MCP clients get. A publishing call over MCP does not run: it waits for a member to approve
it in ThingPrism (docs/ai-core.md §6.3), and the client reads how it went with ``get_approval``."""

import uuid
from typing import Any

from pydantic import Field
from sqlalchemy import select

from thingprism.core.errors import NotFound
from thingprism.modules.identity import service as identity
from thingprism.modules.workspace.schemas import Role

from .models import AgentStep, AgentTask
from .schemas import Risk, StepStatus, TaskSource
from .tools import Args, Tool, ToolContext

STATUS = {
    StepStatus.WAITING: ("waiting", "还在等成员在 ThingPrism 里确认"),
    StepStatus.APPROVED: ("approved", "成员已确认，正在执行"),
    StepStatus.DONE: ("done", "成员已确认，已经执行"),
    StepStatus.FAILED: ("failed", "成员已确认，但执行时出错"),
    StepStatus.DECLINED: ("rejected", "成员拒绝了这个操作"),
    StepStatus.REJECTED: ("rejected", "成员拒绝了这个操作"),
    StepStatus.CANCELLED: ("cancelled", "没有执行：这条记录已停止"),
}


class ApprovalRef(Args):
    step_id: uuid.UUID = Field(description="发布类调用返回的 step_id")


def _get_approval(t: ToolContext, a: ApprovalRef) -> dict[str, Any]:
    row = t.session.execute(
        select(AgentStep, AgentTask)
        .join(AgentTask, AgentTask.id == AgentStep.task_id)
        .where(
            AgentStep.id == a.step_id,
            AgentTask.workspace_id == t.ws,
            AgentTask.created_by == t.ctx.user.id,
            AgentTask.source == TaskSource.MCP.value,
        )
    ).first()
    if row is None:
        raise NotFound("没有这个待确认的操作", code="agent_step_not_found")
    step, task = row
    status, message = STATUS.get(StepStatus(step.status), (step.status, ""))
    names = identity.display_names(t.session, {step.decided_by} if step.decided_by else set())
    return {
        "step_id": step.id,
        "status": status,
        "message": message,
        "summary": step.summary,
        "decided_by": names.get(step.decided_by) if step.decided_by else None,
        "decided_at": step.decided_at.isoformat(timespec="minutes") if step.decided_at else None,
        "note": step.note,
        "result": step.output,
        "error": step.error,
        "link": t.link(f"agent/{task.id}"),
    }


MCP_TOOLS: dict[str, Tool] = {
    tool.name: tool
    for tool in [
        Tool(
            "get_approval",
            "查看确认结果",
            "查看一个等成员确认的操作（发布、重试、取消、改时间）现在怎样了：还在等、已执行（带结果）、出错或被拒绝。",
            Risk.READ,
            Role.VIEWER,
            ApprovalRef,
            _get_approval,
        ),
    ]
}
