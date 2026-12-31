import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import Response

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.sharing.schemas import SeatPlanIn, SeatPlanOut, SeatPlanUpdate
from thingprism.modules.usage import service as usage
from thingprism.modules.usage.schemas import UsageSettingsIO
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature

from . import service, worked
from .schemas import (
    LimitIn,
    MyTeam,
    Removal,
    SeatToRemove,
    ShareChange,
    SharedThing,
    TeamGroupIn,
    TeamGroupOut,
    TeamGroupShareChange,
    TeamGroupUpdate,
    TeamMember,
    TeamUsage,
    UsageBy,
)

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}/team",
    tags=["team"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
)
Reader = Annotated[WorkspaceContext, Depends(require_permission("team.read"))]
Manager = Annotated[WorkspaceContext, Depends(require_permission("team.manage"))]
Remover = Annotated[WorkspaceContext, Depends(require_permission("workspace.members"))]
Days = Annotated[Literal["1", "7", "30"], Query()]
Zone = Annotated[str, Query(max_length=64)]


@router.get("/members", operation_id="listTeamMembers")
def list_members(ctx: Reader, session: DB) -> list[TeamMember]:
    """The members with what they were given and what they used of it this month."""
    return service.members(session, ctx)


@router.get("/mine", operation_id="getMyTeam")
def get_mine(ctx: Reader, session: DB) -> MyTeam:
    return service.mine(session, ctx)


@router.get("/shares", operation_id="listShares")
def list_shares(ctx: Reader, session: DB) -> list[SharedThing]:
    return service.shared_things(session, ctx)


@router.put("/shares", status_code=status.HTTP_204_NO_CONTENT, operation_id="changeShare")
def change_share(data: ShareChange, ctx: Manager, session: DB) -> None:
    """Give something to a member or take it back; saying the same twice changes nothing. A seat that is
    taken back is signed out on its computer."""
    service.change(session, ctx, data)


@router.put("/members/{user_id}/limit", status_code=status.HTTP_204_NO_CONTENT, operation_id="setMemberLimit")
def set_limit(user_id: uuid.UUID, data: LimitIn, ctx: Manager, session: DB) -> None:
    service.set_limit(session, ctx, user_id, data)


@router.get("/members/{user_id}/removal", operation_id="previewRemoval")
def preview_removal(user_id: uuid.UUID, ctx: Remover, session: DB) -> Removal:
    """What is taken back when the member is removed, and what an admin has to do elsewhere."""
    return service.removal(session, ctx, user_id)


@router.get("/settings", operation_id="getTeamSettings")
def get_settings(ctx: Reader, session: DB) -> UsageSettingsIO:
    return usage.settings_of(session, ctx.workspace_id)


@router.put("/settings", operation_id="saveTeamSettings")
def save_settings(data: UsageSettingsIO, ctx: Manager, session: DB) -> UsageSettingsIO:
    return service.save_settings(session, ctx, data)


# ---------------------------------------------------------------- department groups


@router.get("/groups", operation_id="listTeamGroups")
def list_groups(ctx: Reader, session: DB) -> list[TeamGroupOut]:
    """Department groups with their members, shared resources and monthly token budget usage."""
    return service.list_groups(session, ctx)


@router.post("/groups", status_code=status.HTTP_201_CREATED, operation_id="createTeamGroup")
def create_group(data: TeamGroupIn, ctx: Manager, session: DB) -> TeamGroupOut:
    return service.create_group(session, ctx, data)


@router.patch("/groups/{group_id}", operation_id="updateTeamGroup")
def update_group(group_id: uuid.UUID, data: TeamGroupUpdate, ctx: Manager, session: DB) -> TeamGroupOut:
    return service.update_group(session, ctx, group_id, data)


@router.delete("/groups/{group_id}", status_code=status.HTTP_204_NO_CONTENT, operation_id="deleteTeamGroup")
def delete_group(group_id: uuid.UUID, ctx: Manager, session: DB) -> None:
    service.delete_group(session, ctx, group_id)


@router.put(
    "/groups/{group_id}/shares",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="changeGroupShare",
)
def change_group_share(group_id: uuid.UUID, data: TeamGroupShareChange, ctx: Manager, session: DB) -> None:
    """Share or unshare a pool, proxy or the toolkit for every member of this department group."""
    service.change_group_share(session, ctx, group_id, data)


# ---------------------------------------------------------------- seats


@router.post("/seats", status_code=status.HTTP_201_CREATED, operation_id="addSeats")
def add_seats(data: SeatPlanIn, ctx: Manager, session: DB) -> SeatPlanOut:
    """A subscription with seats that the company bought."""
    return service.add_seats(session, ctx, data)


@router.patch("/seats/{seat_id}", operation_id="updateSeats")
def update_seats(seat_id: uuid.UUID, data: SeatPlanUpdate, ctx: Manager, session: DB) -> SeatPlanOut:
    return service.change_seats(session, ctx, seat_id, data)


@router.delete("/seats/{seat_id}", status_code=status.HTTP_204_NO_CONTENT, operation_id="deleteSeats")
def delete_seats(seat_id: uuid.UUID, ctx: Manager, session: DB) -> None:
    service.delete_seats(session, ctx, seat_id)


@router.get("/seats/removed", operation_id="listSeatsToRemove")
def list_seats_to_remove(ctx: Manager, session: DB) -> list[SeatToRemove]:
    """Seats that were taken back here and still have to be removed at the vendor, who charges for them."""
    return service.seats_to_remove(session, ctx)


@router.post("/seats/removed/{id}", status_code=status.HTTP_204_NO_CONTENT, operation_id="seatWasRemoved")
def seat_was_removed(id: uuid.UUID, ctx: Manager, session: DB) -> None:
    """It was removed at the vendor. Also right when somebody else has said so already."""
    service.seat_was_removed(session, ctx, id)


# ---------------------------------------------------------------- usage


@router.get("/usage", operation_id="getTeamUsage")
def get_usage(
    ctx: Reader, session: DB, days: Days = "30", by: UsageBy = "member", tz: Zone = "UTC"
) -> TeamUsage:
    """Only what the team shares. Nobody's own accounts are in it."""
    return worked.report(session, ctx, days=int(days), by=by, tz=tz)


@router.get(
    "/usage/export",
    operation_id="exportTeamUsage",
    response_class=Response,
    responses={200: {"content": {"text/csv": {}}, "description": "One line per member and account"}},
)
def export_usage(ctx: Reader, session: DB, days: Days = "30", tz: Zone = "UTC") -> Response:
    return Response(
        worked.table(session, ctx, days=int(days), tz=tz),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": 'attachment; filename="thingprism-team.csv"',
            "Cache-Control": "no-store",
        },
    )
