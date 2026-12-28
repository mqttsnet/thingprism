"""``/accounts/{account_id}/environment``: always through an account the member may see."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request

from thingprism.core.crypto import SecretBox
from thingprism.core.db import DB, Session
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.accounts import service as accounts
from thingprism.modules.audit import service as audit
from thingprism.modules.devices import service as devices
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature

from . import checking, choosing, opening, places
from . import watching as watching  # tells open pages
from .opening import Owner
from .schemas import EnvironmentCheckIn, EnvironmentOut, EnvironmentUpdate

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}/accounts/{account_id}/environment",
    tags=["environments"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
)
Reader = Annotated[WorkspaceContext, Depends(require_permission("accounts.read"))]
User = Annotated[WorkspaceContext, Depends(require_permission("accounts.use"))]


def _owner(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> Owner:
    row = accounts.get(session, ctx, account_id)
    return Owner(row.workspace_id, row.identity_id, row.provider, row.proxy_id, row.owner_id)


def _out(
    session: Session, ctx: WorkspaceContext, owner: Owner, device_id: uuid.UUID | None = None
) -> EnvironmentOut:
    if device_id is not None:
        devices.get(session, ctx.workspace_id, device_id)
        devices.require_use(session, device_id, ctx.user.id, "view")
    device_id = device_id or places.device_of(session, ctx.workspace_id, owner.identity_id)
    device = devices.get(session, ctx.workspace_id, device_id) if device_id else None
    return checking.out(session, owner, device)


@router.get("", operation_id="getEnvironment")
def get_environment(
    account_id: uuid.UUID, ctx: Reader, session: DB, device_id: uuid.UUID | None = None
) -> EnvironmentOut:
    return _out(session, ctx, _owner(session, ctx, account_id), device_id)


@router.patch("", operation_id="updateEnvironment")
def update_environment(
    account_id: uuid.UUID, data: EnvironmentUpdate, ctx: User, session: DB
) -> EnvironmentOut:
    """Counts from the next page that is opened. What is open stays as it is. A sign-in is its person's, so
    they change it whatever their role; anything else needs the right to manage accounts."""
    row = accounts.get(session, ctx, account_id)
    accounts.require_change(ctx, row)
    owner = _owner(session, ctx, account_id)
    given = data.model_dump(mode="json", include=data.model_fields_set)
    changed = choosing.change(session, ctx.workspace_id, owner.identity_id, given)
    if changed:
        audit.record(
            session, ctx, "account.updated", target_type="account", target_id=row.id, target_label=row.name,
            account_id=row.id, proxy_id=row.proxy_id,
            details={"provider": row.provider, "fields": sorted(changed)},
        )  # fmt: skip
    return _out(session, ctx, owner)


@router.post("/check", operation_id="checkEnvironment")
def check_environment(
    account_id: uuid.UUID, data: EnvironmentCheckIn, ctx: User, session: DB, request: Request
) -> EnvironmentOut:
    """Look at it with a page of our own. The answer comes a little later (live event ``environments``)."""
    owner = _owner(session, ctx, account_id)
    device = opening.usable_device(session, ctx, owner, data.device_id)
    box: SecretBox = request.app.state.secret_box
    checking.start(session, ctx, box, owner, device, request.app.state.settings.proxy_check_url)
    return _out(session, ctx, owner, device.id)


@router.post("/accept-exit", operation_id="acceptEnvironmentExit")
def accept_exit(account_id: uuid.UUID, ctx: User, session: DB) -> EnvironmentOut:
    """The new address of the proxy is fine: pages may open again."""
    owner = _owner(session, ctx, account_id)
    opening.accept_exit(session, owner)
    return _out(session, ctx, owner)
