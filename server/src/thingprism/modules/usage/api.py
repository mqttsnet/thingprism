import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from thingprism.core.db import DB, utcnow
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.accounts import service as accounts
from thingprism.modules.devices import service as devices
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature

from . import service
from .schemas import MemberUsage, UsageOut

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}",
    tags=["usage"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
)
Reader = Annotated[WorkspaceContext, Depends(require_permission("usage.read"))]
Admin = Annotated[WorkspaceContext, Depends(require_permission("workspace.settings"))]
Days = Annotated[Literal["1", "7", "30"], Query()]
Zone = Annotated[str, Query(max_length=64)]


def _names(session: Session, ctx: WorkspaceContext) -> service.Names:
    return service.Names(
        accounts=accounts.names(session, ctx),
        devices={d.id: d.name for d in devices.listing(session, ctx)},
    )


@router.get("/usage", operation_id="getUsage")
def get_usage(
    ctx: Reader, session: DB, days: Days = "7", tz: Zone = "UTC", account_id: uuid.UUID | None = None
) -> UsageOut:
    """Tokens of the last days, today included, split into days of the time zone ``tz``."""
    return service.report(
        session,
        ctx.workspace_id,
        days=int(days),
        tz=service.zone(tz),
        names=_names(session, ctx),
        hidden=service.hidden_from(session, ctx),
        account_id=account_id,
    )


@router.get(
    "/usage/export",
    operation_id="exportUsage",
    response_class=Response,
    responses={
        200: {"content": {"text/csv": {}}, "description": "One line per day, account, project, model"}
    },
)
def export_usage(ctx: Reader, session: DB, days: Days = "30", tz: Zone = "UTC") -> Response:
    text = service.export(
        session,
        ctx.workspace_id,
        days=int(days),
        tz=service.zone(tz),
        names=_names(session, ctx),
        hidden=service.hidden_from(session, ctx),
    )
    return Response(
        text,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="thingprism-usage.csv"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/usage/members", operation_id="listMemberUsage", deprecated=True)
def list_member_usage(ctx: Admin, session: DB) -> list[MemberUsage]:
    """``GET /team/members`` says the same and more; this goes when no page asks for it any more."""
    used = service.used(session, ctx.workspace_id, utcnow())
    return [MemberUsage(user_id=u, tokens=n) for u, n in sorted(used.items(), key=lambda i: -i[1])]
