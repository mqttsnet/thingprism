import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from thingprism.core.crypto import SecretBox
from thingprism.core.db import DB
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.modules.identity import service as identity
from thingprism.modules.workspace.schemas import Role
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, require_role

from . import service
from .schemas import (
    AnnouncementAdminOut,
    AnnouncementIn,
    AnnouncementOut,
    Category,
    ClearIn,
    MailSettingsIn,
    MailSettingsOut,
    MailTest,
    MailTestResult,
    MarkRead,
    NotificationPage,
    NotificationPreferences,
    OutboundMailOut,
    PreferencesUpdate,
    Pulse,
    PulseIn,
    UnreadCount,
)

router = APIRouter(prefix="/api/workspaces/{workspace_id}", tags=["notifications"], responses=ERROR_RESPONSES)
admin = APIRouter(prefix="/api/admin/announcements", tags=["notifications"], responses=ERROR_RESPONSES)

Viewer = Annotated[WorkspaceContext, Depends(require_role(Role.VIEWER))]
Admin = Annotated[WorkspaceContext, Depends(require_permission("workspace.settings"))]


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
def send_test_mail(data: MailTest, ctx: Admin, session: DB, box: Box, request: Request) -> MailTestResult:
    """Send one message with the settings as they are in the form, and wait for the mail server."""
    return service.send_test(session, ctx, data, box, request.app.state.outbound.addresses)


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


# ---------------------------------------------------------------- inbox


@router.get("/notifications", operation_id="listNotifications")
def list_notifications(
    ctx: Viewer,
    session: DB,
    unread_only: bool = False,
    category: Category | None = None,
    before: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
) -> NotificationPage:
    """My notifications in this workspace, newest first. ``before`` is the last ID of the previous page."""
    return service.list_notifications(
        session, ctx, unread_only=unread_only, category=category, before=before, limit=limit
    )


@router.post("/notifications/read", operation_id="markNotificationsRead")
def mark_notifications_read(data: MarkRead, ctx: Viewer, session: DB) -> UnreadCount:
    return service.mark_read(session, ctx, data)


@router.post("/notifications/clear", operation_id="clearNotifications")
def clear_notifications(data: ClearIn, ctx: Viewer, session: DB) -> UnreadCount:
    """Put away all my notifications up to ``up_to``. What I still have to do stays in the to-dos."""
    return service.clear(session, ctx, data)


@router.delete("/notifications/{notification_id}", status_code=204, operation_id="deleteNotification")
def delete_notification(notification_id: uuid.UUID, ctx: Viewer, session: DB) -> None:
    """Put one away. It is gone for me, and I am not told the same thing again because of that."""
    service.delete_notification(session, ctx, notification_id)


@router.post("/notifications/pulse", operation_id="pulseNotifications")
def pulse_notifications(data: PulseIn, ctx: Viewer, session: DB) -> Pulse:
    """Say where I am, and hear what is new: unread count, what to pop up here, announcements in effect.
    Asked for when the live channel says so and once a minute."""
    return service.pulse(session, ctx, data)


# ---------------------------------------------------------------- announcements


@router.get("/announcements", operation_id="listAnnouncements")
def list_announcements(ctx: Viewer, session: DB) -> list[AnnouncementOut]:
    """Announcements in effect for me: this server's and this workspace's."""
    return service.visible_announcements(session, ctx)


@router.post("/announcements/{announcement_id}/read", status_code=204, operation_id="markAnnouncementRead")
def mark_announcement_read(announcement_id: uuid.UUID, ctx: Viewer, session: DB) -> None:
    service.mark_announcement_read(session, ctx, announcement_id)


@router.get("/announcements/manage", operation_id="listWorkspaceAnnouncements")
def list_workspace_announcements(ctx: Admin, session: DB) -> list[AnnouncementAdminOut]:
    """Every announcement of this workspace, scheduled and ended ones too."""
    return service.list_workspace_announcements(session, ctx)


@router.post("/announcements/manage", status_code=201, operation_id="createWorkspaceAnnouncement")
def create_workspace_announcement(data: AnnouncementIn, ctx: Admin, session: DB) -> AnnouncementAdminOut:
    return service.create_workspace_announcement(session, ctx, data)


@router.put("/announcements/manage/{announcement_id}", operation_id="updateWorkspaceAnnouncement")
def update_workspace_announcement(
    announcement_id: uuid.UUID, data: AnnouncementIn, ctx: Admin, session: DB
) -> AnnouncementAdminOut:
    return service.update_workspace_announcement(session, ctx, announcement_id, data)


@router.delete(
    "/announcements/manage/{announcement_id}", status_code=204, operation_id="deleteWorkspaceAnnouncement"
)
def delete_workspace_announcement(announcement_id: uuid.UUID, ctx: Admin, session: DB) -> None:
    service.delete_workspace_announcement(session, ctx, announcement_id)


@admin.get("", operation_id="listSystemAnnouncements")
def list_system_announcements(actor: identity.SuperAdmin, session: DB) -> list[AnnouncementAdminOut]:
    """Announcements to every user on this server."""
    return service.list_system_announcements(session, actor)


@admin.post("", status_code=201, operation_id="createSystemAnnouncement")
def create_system_announcement(
    data: AnnouncementIn, actor: identity.SuperAdmin, session: DB
) -> AnnouncementAdminOut:
    return service.create_system_announcement(session, actor, data)


@admin.put("/{announcement_id}", operation_id="updateSystemAnnouncement")
def update_system_announcement(
    announcement_id: uuid.UUID, data: AnnouncementIn, actor: identity.SuperAdmin, session: DB
) -> AnnouncementAdminOut:
    return service.update_system_announcement(session, actor, announcement_id, data)


@admin.delete("/{announcement_id}", status_code=204, operation_id="deleteSystemAnnouncement")
def delete_system_announcement(announcement_id: uuid.UUID, _: identity.SuperAdmin, session: DB) -> None:
    service.delete_system_announcement(session, announcement_id)
