import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, status

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature

from . import service
from .schemas import (
    PinIn,
    PoolCreate,
    PoolEventOut,
    PoolGrantIn,
    PoolGrantOut,
    PoolMemberIn,
    PoolOut,
    PoolSettings,
    SuggestionAnswer,
)

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}",
    tags=["pools"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
)
Reader = Annotated[WorkspaceContext, Depends(require_permission("pools.read"))]
Manager = Annotated[WorkspaceContext, Depends(require_permission("pools.manage"))]


@router.get("/pools", operation_id="listPools")
def list_pools(ctx: Reader, session: DB) -> list[PoolOut]:
    """The pools this member may use, each with its accounts, who is next and why the others are not."""
    return service.list_pools(session, ctx)


@router.post("/pools", status_code=status.HTTP_201_CREATED, operation_id="createPool")
def create_pool(data: PoolCreate, ctx: Manager, session: DB) -> PoolOut:
    return service.create(session, ctx, data)


@router.get("/pools/{pool_id}", operation_id="getPool")
def get_pool(pool_id: uuid.UUID, ctx: Reader, session: DB) -> PoolOut:
    return service.pool_out(session, ctx, pool_id)


@router.patch("/pools/{pool_id}", operation_id="updatePool")
def update_pool(pool_id: uuid.UUID, data: PoolSettings, ctx: Manager, session: DB) -> PoolOut:
    return service.update(session, ctx, pool_id, data)


@router.delete("/pools/{pool_id}", status_code=204, operation_id="deletePool")
def delete_pool(pool_id: uuid.UUID, ctx: Manager, session: DB) -> None:
    """Dissolve the pool. Its accounts stay."""
    service.delete(session, ctx, pool_id)


@router.put("/pools/{pool_id}/members", operation_id="setPoolMembers")
def set_pool_members(pool_id: uuid.UUID, data: list[PoolMemberIn], ctx: Manager, session: DB) -> PoolOut:
    """The accounts in their new order. An account that is in another pool moves here."""
    return service.set_members(session, ctx, pool_id, data)


@router.post("/pools/{pool_id}/pin", operation_id="pinPoolAccount")
def pin_pool_account(pool_id: uuid.UUID, data: PinIn, ctx: Manager, session: DB) -> PoolOut:
    """Always use this account; ``null`` chooses freely again."""
    return service.pin(session, ctx, pool_id, data.account_id)


@router.post("/pools/{pool_id}/suggestion", operation_id="answerPoolSuggestion")
def answer_pool_suggestion(pool_id: uuid.UUID, data: SuggestionAnswer, ctx: Manager, session: DB) -> PoolOut:
    """Yes or no to the suggested switch."""
    return service.answer(session, ctx, pool_id, data.accept)


@router.get("/pools/{pool_id}/events", operation_id="listPoolEvents")
def list_pool_events(pool_id: uuid.UUID, ctx: Reader, session: DB) -> list[PoolEventOut]:
    """Every switch, newest first."""
    return service.events(session, ctx, pool_id)


@router.post("/pools/{pool_id}/events/{event_id}/revert", operation_id="revertPoolEvent")
def revert_pool_event(pool_id: uuid.UUID, event_id: uuid.UUID, ctx: Manager, session: DB) -> PoolOut:
    """Go back to the account the switch left. It is pinned, so that it stays."""
    return service.revert(session, ctx, pool_id, event_id)


@router.get("/pool-grants", operation_id="listPoolGrants")
def list_pool_grants(ctx: Manager, session: DB) -> list[PoolGrantOut]:
    """Who may use which pool. Owners and admins may use all and are not listed."""
    return service.list_grants(session, ctx)


@router.put("/pools/{pool_id}/grants", operation_id="setPoolGrants")
def set_pool_grants(
    pool_id: uuid.UUID, data: list[PoolGrantIn], ctx: Manager, session: DB
) -> list[PoolGrantOut]:
    return service.set_grants(session, ctx, pool_id, data)
