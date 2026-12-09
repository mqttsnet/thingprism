from typing import Annotated

from fastapi import APIRouter, Depends, Request

from thingprism.core.crypto import SecretBox
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.workspace.schemas import Role
from thingprism.modules.workspace.service import WorkspaceContext, require_role

from . import service
from .schemas import (
    MailSettingsIn,
    MailSettingsOut,
    MailTest,
    MailTestResult,
    NotificationPreferences,
    OutboundMailOut,
    PreferencesUpdate,
)

router = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["notifications"], responses=ERROR_RESPONSES)

Viewer = Annotated[WorkspaceContext, Depends(require_role(Role.VIEWER))]
Admin = Annotated[WorkspaceContext, Depends(require_role(Role.ADMIN))]


def secret_box(request: Request) -> SecretBox:
    return request.app.state.secret_box


Box = Annotated[SecretBox, Depends(secret_box)]


@router.get("/mail", operation_id="getMailSettings")
def get_mail_settings(ctx: Admin, session: DB) -> MailSettingsOut:
    """The outgoing mail server. The password is never returned, only whether one is saved."""
    return service.get_settings(session, ctx)


@router.put("/mail", operation_id="saveMailSettings")
def save_mail_settings(data: MailSettingsIn, ctx: Admin, session: DB, box: Box) -> MailSettingsOut:
    return service.save_settings(session, ctx, data, box)


@router.post("/mail/test", operation_id="sendTestMail")
def send_test_mail(data: MailTest, ctx: Admin, session: DB, box: Box) -> MailTestResult:
    """Send one message with the settings as they are in the form, and wait for the mail server."""
    return service.send_test(session, ctx, data, box)


@router.get("/mail/outbox", operation_id="listOutboundMail")
def list_outbound_mail(ctx: Admin, session: DB) -> list[OutboundMailOut]:
    """The latest 30 messages and how they went."""
    return service.list_outbox(session, ctx)


@router.get("/notifications/preferences", operation_id="getNotificationPreferences")
def get_notification_preferences(ctx: Viewer, session: DB) -> NotificationPreferences:
    return service.get_preferences(session, ctx)


@router.put("/notifications/preferences", operation_id="updateNotificationPreferences")
def update_notification_preferences(
    data: PreferencesUpdate, ctx: Viewer, session: DB
) -> NotificationPreferences:
    return service.update_preferences(session, ctx, data)
