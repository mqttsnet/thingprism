"""Update checks for super admins: the installation's policy, the last result, and 检查更新."""

from fastapi import APIRouter, Request

from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.identity import service as identity

from . import service
from .schemas import UpdateSettingsIn, UpdateStatus

router = APIRouter(prefix="/api/updates", tags=["updates"], responses=ERROR_RESPONSES)


def context(request: Request) -> service.Context:
    """Built once by ``create_app`` from the settings (``app.state.update_context``)."""
    return request.app.state.update_context


@router.get("", operation_id="getUpdates")
def get_updates(_: identity.SuperAdmin, request: Request, session: DB) -> UpdateStatus:
    return service.status(session, context(request))


@router.post("/check", operation_id="checkUpdates")
def check_updates(_: identity.SuperAdmin, request: Request, session: DB) -> UpdateStatus:
    """Look for a new release now. Answers within about ten seconds, also when GitHub cannot be
    reached (``error`` says why)."""
    return service.check_now(session, context(request))


@router.put("/settings", operation_id="putUpdateSettings")
def put_update_settings(
    body: UpdateSettingsIn, actor: identity.SuperAdmin, request: Request, session: DB
) -> UpdateStatus:
    return service.save_settings(session, actor, body, context(request))
