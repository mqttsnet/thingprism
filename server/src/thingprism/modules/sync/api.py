"""``/sync``: this list on several computers. For the owner of the workspace, on an application that runs on
their own computer: a server in a container is nobody's, and only keeps the boxes (``modules/vault``)."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status

from thingprism.core.db import DB, only_waiting
from thingprism.core.errors import ERROR_RESPONSES, Conflict
from thingprism.modules.backups import service as backups
from thingprism.modules.identity import service as identity
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature

from . import service
from .reasons import reason
from .schemas import (
    SyncAnswer,
    SyncChoice,
    SyncCode,
    SyncInvitation,
    SyncInvitationState,
    SyncLeft,
    SyncLink,
    SyncLook,
    SyncOut,
    SyncPassword,
    SyncRecovery,
    SyncSecrets,
    SyncStarted,
)
from .syncer import Syncer

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}/sync",
    tags=["sync"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
)
Owner = Annotated[WorkspaceContext, Depends(require_permission("accounts.export"))]
"""The box has the passwords of proxies in it, and API keys when they are synced: the same right as for the
file with them."""


def _syncer(request: Request) -> Syncer:
    syncer: Syncer | None = request.app.state.syncer
    if syncer is None:
        raise Conflict.because(reason("sync_is_server"))
    return syncer


Sync = Annotated[Syncer, Depends(_syncer)]


@router.get("", operation_id="getSync")
def get_sync(ctx: Owner, session: DB, syncer: Sync, request: Request) -> SyncOut:
    out = service.show(session, ctx, syncer)
    out.also_keeps = request.app.state.settings.deployment != "desktop"
    return out


@router.post("/look", operation_id="lookAtSync")
def look(ctx: Owner, session: DB, syncer: Sync, request: Request, data: SyncLink) -> SyncLook:
    """Where a link leads. Nothing is joined and the link can still be used: ask the person now."""
    session.commit()
    with only_waiting(session):
        return service.look(syncer, data.link, request.app.state.outbound.addresses)


@router.post("/start", operation_id="startSync")
def start(ctx: Owner, session: DB, syncer: Sync, request: Request, data: SyncLink) -> SyncStarted:
    """Join with a link. The first computer begins the list and gets the recovery code. A later one is let
    in, and says with ``begin`` that the two lists shall become one."""
    session.commit()
    with only_waiting(session):
        code = service.start(session, ctx, syncer, data.link, request.app.state.outbound.addresses)
    return service.started(session, ctx, syncer, code)


@router.post("/code", operation_id="enterRecoveryCode")
def enter_code(ctx: Owner, session: DB, syncer: Sync, data: SyncCode) -> SyncOut:
    session.commit()
    with only_waiting(session):
        service.enter_code(ctx, syncer, data.code.get_secret_value())
    return service.show(session, ctx, syncer)


@router.post("/begin", operation_id="beginSync")
def begin(ctx: Owner, session: DB, syncer: Sync, request: Request) -> SyncOut:
    """The list here and the one that is synced become one."""
    settings, engine = request.app.state.settings, request.app.state.engine
    service.begin(session, ctx, syncer, lambda: backups.make(settings, engine))
    session.commit()
    return service.show(session, ctx, syncer)


@router.post("/now", operation_id="syncNow")
def now(ctx: Owner, session: DB, syncer: Sync) -> SyncOut:
    session.commit()
    with only_waiting(session):
        service.now(ctx, syncer)
    return service.show(session, ctx, syncer)


@router.post("/invitations", operation_id="inviteComputer", status_code=status.HTTP_201_CREATED)
def invite(ctx: Owner, session: DB, syncer: Sync, data: SyncPassword) -> SyncInvitation:
    """A link for one more computer. Whoever has it gets the whole list, so it takes one's password."""
    identity.confirm_password(session, ctx.user.id, data.my_password.get_secret_value())
    session.commit()
    with only_waiting(session):
        return service.invite(ctx, syncer)


@router.get("/invitations/{invitation_id}", operation_id="readInvitation")
def read_invitation(ctx: Owner, session: DB, syncer: Sync, invitation_id: uuid.UUID) -> SyncInvitationState:
    """Asked while the link is shown; this is also what lets the other computer in."""
    session.commit()
    with only_waiting(session):
        return service.invitation(ctx, syncer, invitation_id)


@router.delete("/computers/{computer_id}", operation_id="removeSyncComputer")
def remove_computer(ctx: Owner, session: DB, syncer: Sync, computer_id: uuid.UUID) -> SyncOut:
    service.remove_computer(session, ctx, syncer, computer_id)
    return service.show(session, ctx, syncer)


@router.put("/secrets", operation_id="setSyncSecrets")
def set_secrets(ctx: Owner, session: DB, syncer: Sync, data: SyncSecrets) -> SyncOut:
    """Whether API keys and secrets of one-time codes go along. What a computer has it keeps."""
    identity.confirm_password(session, ctx.user.id, data.my_password.get_secret_value())
    session.commit()
    service.set_secrets(session, ctx, syncer, data.on)
    return service.show(session, ctx, syncer)


@router.post("/recovery", operation_id="renewRecoveryCode")
def renew_recovery_code(ctx: Owner, session: DB, syncer: Sync, data: SyncPassword) -> SyncRecovery:
    """Another recovery code. It is shown now and never again, and the one before opens nothing any more."""
    identity.confirm_password(session, ctx.user.id, data.my_password.get_secret_value())
    session.commit()
    return SyncRecovery(recovery_code=service.new_recovery_code(session, ctx, syncer))


@router.post("/recovery/saved", operation_id="saveRecoveryCode")
def recovery_is_saved(ctx: Owner, session: DB, syncer: Sync) -> SyncOut:
    service.recovery_is_saved(ctx, syncer)
    return service.show(session, ctx, syncer)


@router.post("/answers", operation_id="answerDeletions")
def answer(ctx: Owner, session: DB, syncer: Sync, data: SyncAnswer) -> SyncOut:
    """About accounts that were deleted on one computer and are still on another."""
    session.commit()
    service.answer(ctx, syncer, data.ids, keep=data.keep)
    return service.show(session, ctx, syncer)


@router.post("/choices", operation_id="chooseValue")
def choose(ctx: Owner, session: DB, syncer: Sync, data: SyncChoice) -> SyncOut:
    """Between two values that two computers wrote without knowing of each other."""
    session.commit()
    service.choose(ctx, syncer, data)
    return service.show(session, ctx, syncer)


@router.delete("", operation_id="stopSync")
def stop(ctx: Owner, session: DB, syncer: Sync, erase: bool = False) -> SyncLeft:
    """This computer syncs no more and keeps its list. ``erase``: the last one takes along what the server
    has."""
    session.commit()
    with only_waiting(session):
        return service.stop(session, ctx, syncer, erase=erase)
