"""Notifications, announcements and mail.

- **Notifications** are things one member should know about (a failed publish, an account to log in
  again, an AI task waiting for them). They come from the audit log (``audit.subscribe``) and from
  other modules through ``notify``, in the transaction that records them. Every one lands in the
  member's inbox; the app polls ``pulse`` and pops up the categories the member did not mute.
- **Mail** is one more channel: while the workspace has mail turned on, each member's notifications
  also wait ``delay`` and go out together in one digest, so a burst of failures is one message. The
  ``Mailer`` thread sends queued mail outside any transaction and retries a few times.
- **Announcements** are notices with a lifetime, from workspace admins (to the workspace, a role or
  some members) and from super admins (to everyone on this server).

"""

import html
import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any, Literal, cast

from sqlalchemy import ColumnElement, CursorResult, delete, func, or_, select, update
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox, SecretUnreadable
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict, NotFound
from thingprism.integrations import mail
from thingprism.modules.accounts import service as accounts
from thingprism.modules.audit import service as audit
from thingprism.modules.audit.schemas import Recorded
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import PlatformRole, UserOut
from thingprism.modules.platforms import service as platforms
from thingprism.modules.publishing import service as publishing
from thingprism.modules.updates import service as updates
from thingprism.modules.updates.schemas import UpdateRelease
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import ROLE_LABELS, ROLE_RANK, Role
from thingprism.modules.workspace.service import WorkspaceContext

from .models import (
    Announcement,
    AnnouncementRead,
    MailSettings,
    Notification,
    NotificationEvent,
    NotificationPreference,
    OutboundMail,
)
from .schemas import (
    CATEGORY_LABELS,
    CHANNELS,
    FOR_EVERYONE,
    FOR_SUPERADMINS,
    AnnouncementAdminOut,
    AnnouncementIn,
    AnnouncementOut,
    Category,
    CategoryPreference,
    Level,
    MailDelivery,
    MailSettingsIn,
    MailSettingsOut,
    MailTest,
    MailTestResult,
    MarkRead,
    NotificationChannel,
    NotificationOut,
    NotificationPage,
    NotificationPreferences,
    OutboundMailOut,
    PreferencesUpdate,
    Pulse,
    UnreadCount,
)

MAX_ATTEMPTS = 5
RETRY_AFTER = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15), timedelta(hours=1))
STUCK_AFTER = timedelta(minutes=10)
RUNNER_OFFLINE_AFTER = timedelta(minutes=5)
DIGEST_LIMIT = 30
PERMANENT = {"recipient_refused"}
KEEP_READ = timedelta(days=90)
KEEP_UNREAD = timedelta(days=365)
PULSE_LIMIT = 10


Status = Literal["queued", "sending", "sent", "failed"]


class MailFailed(AppError):
    status = 400
    code = "mail_failed"


class MailNotReady(Conflict):
    code = "mail_not_configured"


class InvalidAnnouncement(AppError):
    status = 422
    code = "invalid_announcement"


def _context(workspace_id: uuid.UUID) -> str:
    return f"mail:{workspace_id}"


# ---------------------------------------------------------------- settings


def _settings(session: Session, workspace_id: uuid.UUID) -> MailSettings | None:
    return session.get(MailSettings, workspace_id)


def mail_enabled(session: Session, workspace_id: uuid.UUID) -> bool:
    row = _settings(session, workspace_id)
    return bool(row and row.enabled)


def get_settings(session: Session, ctx: WorkspaceContext) -> MailSettingsOut:
    row = _settings(session, ctx.workspace_id)
    if row is None:
        return MailSettingsOut(
            configured=False,
            enabled=False,
            host="",
            port=465,
            security="ssl",
            username="",
            password_set=False,
            from_address="",
            from_name="ThingPrism",
            site_url="",
            updated_at=None,
            updated_by_name=None,
        )
    return MailSettingsOut(
        configured=True,
        enabled=row.enabled,
        host=row.host,
        port=row.port,
        security=cast(mail.Security, row.security),
        username=row.username,
        password_set=bool(row.password_sealed),
        from_address=row.from_address,
        from_name=row.from_name,
        site_url=row.site_url,
        updated_at=row.updated_at,
        updated_by_name=identity.display_names(session, [row.updated_by]).get(row.updated_by)
        if row.updated_by
        else None,
    )


def save_settings(
    session: Session, ctx: WorkspaceContext, data: MailSettingsIn, box: SecretBox
) -> MailSettingsOut:
    row = _settings(session, ctx.workspace_id)
    if row is None:
        row = MailSettings(
            workspace_id=ctx.workspace_id, host=data.host, port=data.port, security=data.security
        )
        session.add(row)
    row.enabled = data.enabled
    row.host = data.host.strip()
    row.port = data.port
    row.security = data.security
    row.username = data.username.strip()
    if data.password is not None:
        row.password_sealed = (
            box.seal(data.password, context=_context(ctx.workspace_id)) if data.password else None
        )
    row.from_address = data.from_address.strip()
    row.from_name = data.from_name.strip()
    row.site_url = data.site_url.strip().rstrip("/")
    row.updated_by = ctx.user.id
    row.updated_at = utcnow()
    session.flush()
    audit.record(
        session,
        ctx,
        "settings.mail_changed",
        target_type="settings",
        target_label="邮件服务",
        details={"enabled": data.enabled, "host": row.host, "port": row.port},
    )
    return get_settings(session, ctx)


def _password(row: MailSettings, box: SecretBox) -> str | None:
    if not row.password_sealed:
        return None
    try:
        return box.open(row.password_sealed, context=_context(row.workspace_id))
    except SecretUnreadable:
        raise MailNotReady(
            "邮件密码无法解密（服务密钥可能已更换），请在「设置 → 邮件服务」里重新填写",
            code="mail_password_unreadable",
        ) from None


def _server(row: MailSettings, box: SecretBox) -> mail.Server:
    return mail.Server(
        host=row.host,
        port=row.port,
        security=cast(mail.Security, row.security),
        username=row.username,
        password=_password(row, box),
        from_address=row.from_address,
        from_name=row.from_name,
    )


def send_test(session: Session, ctx: WorkspaceContext, data: MailTest, box: SecretBox) -> MailTestResult:
    """Send one message with the settings in the form, saved or not. Waits for the mail server."""
    form = data.settings
    password = form.password
    if password is None:
        saved = _settings(session, ctx.workspace_id)
        password = _password(saved, box) if saved else None
    server = mail.Server(
        host=form.host.strip(),
        port=form.port,
        security=form.security,
        username=form.username.strip(),
        password=password or None,
        from_address=form.from_address.strip(),
        from_name=form.from_name.strip(),
    )
    workspace_name = workspace.workspace_name(session, ctx.workspace_id)
    text = (
        f"{ctx.user.display_name}，你好：\n\n"
        f"这是工作区「{workspace_name}」的测试邮件。收到它，说明 ThingPrism 可以用这个邮件服务发信了。\n"
    )
    try:
        mail.send(server, mail.Mail(to=data.to, subject=f"ThingPrism 测试邮件 · {workspace_name}", text=text))
    except mail.MailError as exc:
        raise MailFailed(exc.message, details={"reason": exc.code, "detail": exc.detail}) from None
    return MailTestResult(sent_to=data.to)


def list_outbox(session: Session, ctx: WorkspaceContext, limit: int = 30) -> list[OutboundMailOut]:
    rows = session.scalars(
        select(OutboundMail)
        .where(OutboundMail.workspace_id == ctx.workspace_id)
        .order_by(OutboundMail.created_at.desc(), OutboundMail.id.desc())
        .limit(limit)
    ).all()
    return [
        OutboundMailOut(
            id=r.id,
            to_address=r.to_address,
            kind=r.kind,
            subject=r.subject,
            status=cast(Status, r.status),
            attempts=r.attempts,
            last_error=r.last_error,
            created_at=r.created_at,
            sent_at=r.sent_at,
        )
        for r in rows
    ]


# ---------------------------------------------------------------- invitations


def queue_invitation(
    session: Session,
    ctx: WorkspaceContext,
    *,
    invitation_id: uuid.UUID,
    email: str,
    token: str,
    role: Role,
    expires_at: datetime,
) -> None:
    row = _settings(session, ctx.workspace_id)
    if row is None or not row.enabled:
        raise MailNotReady("还没有启用邮件服务，请先在「设置 → 邮件服务」里配置")
    if not row.site_url:
        raise MailNotReady("邮件服务里还没有填写站点地址，邮件里的邀请链接需要它")
    name = workspace.workspace_name(session, ctx.workspace_id)
    link = f"{row.site_url}/invite/{token}"
    days = max(1, round((expires_at - utcnow()) / timedelta(days=1)))
    role_label = ROLE_LABELS[role]
    inviter = ctx.user.display_name
    text = (
        f"你好：\n\n{inviter} 邀请你以「{role_label}」的身份加入 ThingPrism 工作区「{name}」。\n\n"
        f"打开这个链接接受邀请：\n{link}\n\n"
        f"链接 {days} 天内有效，只能使用一次。如果你不认识邀请人，忽略这封邮件即可。\n"
    )
    body = (
        "<p>你好：</p>"
        f"<p>{_e(inviter)} 邀请你以「{_e(role_label)}」的身份加入 ThingPrism 工作区「{_e(name)}」。</p>"
        f'<p><a href="{_e(link)}" style="{BUTTON}">接受邀请</a></p>'
        f'<p style="{MUTED}">链接 {days} 天内有效，只能使用一次。'
        f"如果你不认识邀请人，忽略这封邮件即可。<br>{_e(link)}</p>"
    )
    session.add(
        OutboundMail(
            workspace_id=ctx.workspace_id,
            to_address=email,
            kind="invitation",
            ref_id=invitation_id,
            subject=f"{inviter} 邀请你加入 ThingPrism 工作区「{name}」"[:200],
            body_text=text,
            body_html=_page(body),
        )
    )
    session.flush()


def deliveries(session: Session, ref_ids: list[uuid.UUID]) -> dict[uuid.UUID, MailDelivery]:
    """The latest mail sent for each of ``ref_ids`` (invitations)."""
    if not ref_ids:
        return {}
    rows = session.scalars(
        select(OutboundMail).where(OutboundMail.ref_id.in_(ref_ids)).order_by(OutboundMail.created_at)
    ).all()
    return {
        r.ref_id: MailDelivery(status=cast(Status, r.status), error=r.last_error, sent_at=r.sent_at)
        for r in rows
        if r.ref_id
    }


# ---------------------------------------------------------------- preferences


def _preferences(
    session: Session, workspace_id: uuid.UUID, user_ids: set[uuid.UUID]
) -> dict[uuid.UUID, NotificationPreference]:
    rows = session.scalars(
        select(NotificationPreference).where(
            NotificationPreference.workspace_id == workspace_id, NotificationPreference.user_id.in_(user_ids)
        )
    ).all()
    return {r.user_id: r for r in rows}


def _muted(row: NotificationPreference | None, channel: NotificationChannel) -> set[str]:
    if row is None:
        return set()
    return set((row.muted if channel == NotificationChannel.EMAIL else row.muted_push) or [])


def get_preferences(session: Session, ctx: WorkspaceContext) -> NotificationPreferences:
    row = _preferences(session, ctx.workspace_id, {ctx.user.id}).get(ctx.user.id)
    email, push = _muted(row, NotificationChannel.EMAIL), _muted(row, NotificationChannel.PUSH)
    admin = ROLE_RANK[ctx.role] >= ROLE_RANK[Role.ADMIN]
    superadmin = ctx.user.platform_role == PlatformRole.SUPERADMIN
    categories = [
        CategoryPreference(
            key=c,
            label=label,
            description=description,
            channels=[ch for ch in NotificationChannel if ch in CHANNELS[c]],
            push=NotificationChannel.PUSH in CHANNELS[c] and c.value not in push,
            email=NotificationChannel.EMAIL in CHANNELS[c] and c.value not in email,
        )
        for c, (label, description) in CATEGORY_LABELS.items()
        if (superadmin if c in FOR_SUPERADMINS else admin or c in FOR_EVERYONE)
    ]
    return NotificationPreferences(
        email=ctx.user.email, mail_enabled=mail_enabled(session, ctx.workspace_id), categories=categories
    )


def update_preferences(
    session: Session, ctx: WorkspaceContext, data: PreferencesUpdate
) -> NotificationPreferences:
    row = session.get(NotificationPreference, (ctx.workspace_id, ctx.user.id))
    if row is None:
        row = NotificationPreference(
            workspace_id=ctx.workspace_id, user_id=ctx.user.id, muted=[], muted_push=[]
        )
        session.add(row)
    if data.muted is not None:
        row.muted = sorted({c.value for c in data.muted})
    if data.muted_push is not None:
        row.muted_push = sorted({c.value for c in data.muted_push})
    row.updated_at = utcnow()
    session.flush()
    return get_preferences(session, ctx)


# ---------------------------------------------------------------- notifications


def notify(
    session: Session,
    workspace_id: uuid.UUID,
    user_ids: Iterable[uuid.UUID | None],
    category: Category,
    *,
    title: str,
    detail: str = "",
    link: str = "",
    ref_id: uuid.UUID | None = None,
    level: Level = "info",
) -> int:
    """Tell each of ``user_ids`` who is a member: always in their inbox, by mail too while the
    workspace sends mail and they did not turn ``category`` off. Returns how many were told."""
    wanted = {u for u in user_ids if u}
    if not wanted:
        return 0
    members = workspace.member_ids(session, workspace_id)
    people = sorted(u for u in wanted if u in members)
    if not people:
        return 0
    by_mail = NotificationChannel.EMAIL in CHANNELS[category] and mail_enabled(session, workspace_id)
    prefs = _preferences(session, workspace_id, set(people)) if by_mail else {}
    title, detail, link = title[:200], detail[:500], link[:300]
    for user_id in people:
        session.add(
            Notification(
                workspace_id=workspace_id,
                user_id=user_id,
                category=category.value,
                level=level,
                title=title,
                detail=detail,
                link=link,
                ref_id=ref_id,
            )
        )
        if by_mail and category.value not in _muted(prefs.get(user_id), NotificationChannel.EMAIL):
            session.add(
                NotificationEvent(
                    workspace_id=workspace_id,
                    user_id=user_id,
                    category=category.value,
                    title=title,
                    detail=detail,
                    link=link,
                    ref_id=ref_id,
                )
            )
    return len(people)


def notify_users(
    session: Session,
    user_ids: Iterable[uuid.UUID | None],
    category: Category,
    *,
    title: str,
    detail: str = "",
    link: str = "",
    ref_id: uuid.UUID | None = None,
    level: Level = "info",
) -> int:
    """Tell people about something that concerns the whole server rather than one workspace. It shows
    in their inbox in every workspace and pops up like any other; it is never mailed. ``link`` may
    start with ``/w/-/``, which the app reads as the workspace open at the time."""
    people = sorted({u for u in user_ids if u})
    for user_id in people:
        session.add(
            Notification(
                workspace_id=None,
                user_id=user_id,
                category=category.value,
                level=level,
                title=title[:200],
                detail=detail[:500],
                link=link[:300],
                ref_id=ref_id,
            )
        )
    return len(people)


def notify_superadmins(
    session: Session,
    category: Category,
    *,
    title: str,
    detail: str = "",
    link: str = "",
    ref_id: uuid.UUID | None = None,
    level: Level = "info",
) -> int:
    """``notify_users`` for every active super admin (a new version is out, for example)."""
    return notify_users(
        session,
        identity.superadmin_ids(session),
        category,
        title=title,
        detail=detail,
        link=link,
        ref_id=ref_id,
        level=level,
    )


def _admins(session: Session, workspace_id: uuid.UUID) -> set[uuid.UUID | None]:
    return set(workspace.member_ids(session, workspace_id, Role.ADMIN))


def _publish_place(details: dict[str, object]) -> str:
    platform = details.get("platform")
    return " · ".join(
        p
        for p in (
            platforms.platform_name(str(platform)) if platform else "",
            str(details.get("account") or ""),
        )
        if p
    )


def on_audit(session: Session, event: Recorded) -> None:
    """Turn the audit events members care about into notifications."""
    action = event.action
    if action not in WATCHED:
        return
    ws = event.workspace_id
    details = event.details
    label = event.target_label or "未命名"
    job_link = f"/w/{ws}/publish?job={event.target_id}" if event.target_id else f"/w/{ws}/publish"
    if action in ("publish.failed", "publish.unknown", "publish.ready"):
        people = _admins(session, ws)
        if event.target_id:
            people.add(publishing.job_creator(session, event.target_id))
        if event.account_id:
            people.add(accounts.account_owner(session, event.account_id))
        category = Category.PUBLISH_PROBLEM
        if action == "publish.failed":
            title = f"发布失败：{label}"
            reason = str(details.get("reason") or "")
        elif action == "publish.ready":
            category = Category.PUBLISH_READY
            title = f"已填好，等你发布：{label}"
            reason = "内容已经填进平台的发布页，核对后在平台上点发布"
        else:
            title = f"发布结果待确认：{label}"
            reason = (
                "执行中断，不确定是否已经发出，请到平台上核对"
                if details.get("state") == "interrupted"
                else "平台没有给出明确结果，请到平台上核对"
            )
        notify(
            session,
            ws,
            people,
            category,
            title=title,
            detail=" · ".join(p for p in (_publish_place(details), reason) if p),
            link=job_link,
            ref_id=event.target_id,
            level="error" if action == "publish.failed" else "warning",
        )
    elif action == "publish.succeeded":
        people: set[uuid.UUID | None] = set()
        if event.target_id:
            people.add(publishing.job_creator(session, event.target_id))
        if event.account_id:
            people.add(accounts.account_owner(session, event.account_id))
        notify(
            session,
            ws,
            people,
            Category.PUBLISH_DONE,
            title=f"发布成功：{label}",
            detail=_publish_place(details),
            link=job_link,
            ref_id=event.target_id,
            level="success",
        )
    elif action in ("account.verification_needed", "account.login_lost"):
        people = _admins(session, ws)
        if event.account_id:
            people.add(accounts.account_owner(session, event.account_id))
        verb = "需要验证" if action == "account.verification_needed" else "需要重新登录"
        notify(
            session,
            ws,
            people,
            Category.ACCOUNT_PROBLEM,
            title=f"账号{verb}：{label}",
            detail=str(details.get("message") or ""),
            link=f"/w/{ws}/accounts?account={event.account_id}" if event.account_id else f"/w/{ws}/accounts",
            ref_id=event.account_id,
            level="warning",
        )
    elif action == "publish.platform_paused":
        # Once per pause: the pause is recorded once, however many page changes led to it.
        platform = str(details.get("platform") or "")
        notify(
            session,
            ws,
            _admins(session, ws) - {event.actor_id},
            Category.PLATFORM_PAUSED,
            title=f"{platforms.platform_name(platform)}的发布队列已暂停",
            detail=str(details.get("message") or ""),
            link=f"/w/{ws}/publish?platform={platform}" if platform else f"/w/{ws}/publish",
            level="error" if details.get("code") == "page_changed" else "warning",
        )
    elif action == "member.joined":
        people = _admins(session, ws) - {event.target_id}
        role = details.get("role")
        notify(
            session,
            ws,
            people,
            Category.MEMBER_JOINED,
            title=f"{label} 通过邀请加入了工作区",
            detail=f"角色：{ROLE_LABELS[Role(role)]}" if role in Role._value2member_map_ else "",
            link=f"/w/{ws}/settings/members",
            ref_id=event.target_id,
        )
    elif action == "member.role_changed" and event.target_id and event.target_id != event.actor_id:
        before, after = details.get("from"), details.get("to")
        if after not in Role._value2member_map_:
            return
        was = f"，之前是「{ROLE_LABELS[Role(before)]}」" if before in Role._value2member_map_ else ""
        name = workspace.workspace_name(session, ws)
        notify(
            session,
            ws,
            [event.target_id],
            Category.MEMBERSHIP,
            title=f"你在工作区「{name}」的角色变为「{ROLE_LABELS[Role(after)]}」",
            detail=f"由 {event.actor_name} 修改{was}",
            link=f"/w/{ws}",
            ref_id=event.target_id,
        )


WATCHED = {
    "publish.failed",
    "publish.unknown",
    "publish.ready",
    "publish.succeeded",
    "account.verification_needed",
    "account.login_lost",
    "publish.platform_paused",
    "member.joined",
    "member.role_changed",
}

audit.subscribe(on_audit)


def on_new_release(session: Session, release: UpdateRelease) -> None:
    """A newer ThingPrism is out: tell the super admins, in every workspace. The update check
    announces each release once and leaves out the ones they chose to skip."""
    notify_superadmins(
        session,
        Category.SYSTEM_UPDATE,
        title=f"ThingPrism {release.version} 可以更新了",
        detail="到「设置 → 关于与诊断」看更新内容和升级方法",
        link="/w/-/settings/about",
    )


updates.on_new_release(on_new_release)


def check_runners(session: Session, now: datetime) -> int:
    """Runners offline for a while, once per outage. Returns how many admins were told."""
    count = 0
    for workspace_id in workspace.workspace_ids(session):
        for runner_id, name, last_seen in accounts.offline_runners(session, workspace_id, now):
            if now - last_seen < RUNNER_OFFLINE_AFTER:
                continue
            told = session.scalar(
                select(func.count())
                .select_from(Notification)
                .where(
                    Notification.ref_id == runner_id,
                    Notification.category == Category.RUNNER_OFFLINE.value,
                    Notification.created_at > last_seen,
                )
            )
            if told:
                continue
            count += notify(
                session,
                workspace_id,
                _admins(session, workspace_id),
                Category.RUNNER_OFFLINE,
                title=f"执行节点离线：{name}",
                detail="这个节点上的账号暂时不能登录和发布。检查那台电脑和网络，节点重新连上后会自动继续。",
                link=f"/w/{workspace_id}/runners",
                ref_id=runner_id,
                level="warning",
            )
    return count


# ---------------------------------------------------------------- inbox


def _mine(ctx: WorkspaceContext) -> tuple[ColumnElement[bool], ColumnElement[bool]]:
    """This member's notifications in this workspace, and their server-wide ones."""
    return (
        Notification.user_id == ctx.user.id,
        or_(Notification.workspace_id == ctx.workspace_id, Notification.workspace_id.is_(None)),
    )


def _notification_out(row: Notification) -> NotificationOut:
    return NotificationOut(
        id=row.id,
        category=Category(row.category),
        level=cast(Level, row.level),
        title=row.title,
        detail=row.detail,
        link=row.link,
        read=row.read_at is not None,
        created_at=row.created_at,
    )


def unread_count(session: Session, ctx: WorkspaceContext) -> int:
    return (
        session.scalar(
            select(func.count()).select_from(Notification).where(*_mine(ctx), Notification.read_at.is_(None))
        )
        or 0
    )


def list_notifications(
    session: Session,
    ctx: WorkspaceContext,
    *,
    unread_only: bool = False,
    category: Category | None = None,
    before: uuid.UUID | None = None,
    limit: int = 30,
) -> NotificationPage:
    """Newest first; ``before`` is the last ID of the previous page."""
    query = select(Notification).where(*_mine(ctx))
    if unread_only:
        query = query.where(Notification.read_at.is_(None))
    if category is not None:
        query = query.where(Notification.category == category.value)
    if before is not None:
        query = query.where(Notification.id < before)
    rows = session.scalars(query.order_by(Notification.id.desc()).limit(limit + 1)).all()
    return NotificationPage(
        items=[_notification_out(r) for r in rows[:limit]],
        has_more=len(rows) > limit,
        unread=unread_count(session, ctx),
    )


def mark_read(session: Session, ctx: WorkspaceContext, data: MarkRead) -> UnreadCount:
    query = update(Notification).where(*_mine(ctx), Notification.read_at.is_(None))
    if not data.all:
        if not data.ids:
            return UnreadCount(unread=unread_count(session, ctx))
        query = query.where(Notification.id.in_(data.ids))
    session.execute(query.values(read_at=utcnow()).execution_options(synchronize_session=False))
    return UnreadCount(unread=unread_count(session, ctx))


def delete_notification(session: Session, ctx: WorkspaceContext, notification_id: uuid.UUID) -> None:
    row = session.get(Notification, notification_id)
    if row is None or row.workspace_id not in (None, ctx.workspace_id) or row.user_id != ctx.user.id:
        raise NotFound("通知不存在", code="notification_not_found")
    session.delete(row)


def pulse(session: Session, ctx: WorkspaceContext, after: uuid.UUID | None) -> Pulse:
    """What changed since ``after``: the app polls this to update the bell and pop up what is new.
    Without ``after`` (the app just opened) nothing counts as new, so old notifications do not pop up."""
    cursor = session.scalar(
        select(Notification.id).where(*_mine(ctx)).order_by(Notification.id.desc()).limit(1)
    )
    latest: list[NotificationOut] = []
    if after is not None and cursor is not None and cursor > after:
        rows = session.scalars(
            select(Notification)
            .where(*_mine(ctx), Notification.id > after, Notification.read_at.is_(None))
            .order_by(Notification.id.desc())
            .limit(PULSE_LIMIT)
        ).all()
        latest = [_notification_out(r) for r in rows]
    return Pulse(
        unread=unread_count(session, ctx),
        latest=latest,
        cursor=cursor,
        announcements=visible_announcements(session, ctx),
    )


def prune(session: Session, now: datetime) -> int:
    """Read notifications go after ``KEEP_READ``, any after ``KEEP_UNREAD``."""
    result = cast(
        CursorResult[tuple[()]],
        session.execute(
            delete(Notification).where(
                or_(
                    Notification.read_at < now - KEEP_READ,
                    Notification.created_at < now - KEEP_UNREAD,
                )
            )
        ),
    )
    return result.rowcount


# ---------------------------------------------------------------- announcements


def _status(row: Announcement, now: datetime) -> str:
    if row.starts_at > now:
        return "scheduled"
    if row.ends_at is not None and row.ends_at <= now:
        return "ended"
    return "active"


def _sees(row: Announcement, user_id: uuid.UUID, role: Role) -> bool:
    if row.workspace_id is None:
        return True
    if row.user_ids is not None and str(user_id) not in row.user_ids:
        return False
    return row.min_role is None or ROLE_RANK[role] >= ROLE_RANK[Role(row.min_role)]


def _read_ids(session: Session, user_id: uuid.UUID, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    if not ids:
        return set()
    return set(
        session.scalars(
            select(AnnouncementRead.announcement_id).where(
                AnnouncementRead.user_id == user_id, AnnouncementRead.announcement_id.in_(ids)
            )
        ).all()
    )


def _announcement_out(row: Announcement, read: bool) -> AnnouncementOut:
    return AnnouncementOut(
        id=row.id,
        scope="system" if row.workspace_id is None else "workspace",
        title=row.title,
        body=row.body,
        level=cast(Level, row.level),
        display=cast(Any, row.display),
        link=row.link,
        link_label=row.link_label,
        pinned=row.pinned,
        starts_at=row.starts_at,
        ends_at=row.ends_at,
        author_name=row.author_name,
        read=read,
    )


def _in_effect(now: datetime) -> tuple[ColumnElement[bool], ColumnElement[bool]]:
    return Announcement.starts_at <= now, or_(Announcement.ends_at.is_(None), Announcement.ends_at > now)


def visible_announcements(session: Session, ctx: WorkspaceContext) -> list[AnnouncementOut]:
    """Announcements in effect for this member: the server's and this workspace's, pinned first."""
    now = utcnow()
    rows = [
        r
        for r in session.scalars(
            select(Announcement)
            .where(
                or_(Announcement.workspace_id == ctx.workspace_id, Announcement.workspace_id.is_(None)),
                *_in_effect(now),
            )
            .order_by(Announcement.pinned.desc(), Announcement.starts_at.desc(), Announcement.id.desc())
            .limit(100)
        ).all()
        if _sees(r, ctx.user.id, ctx.role)
    ]
    read = _read_ids(session, ctx.user.id, [r.id for r in rows])
    # The author has read what they wrote: it never pops up or shows a banner for them.
    return [_announcement_out(r, r.id in read or r.created_by == ctx.user.id) for r in rows[:50]]


def mark_announcement_read(session: Session, ctx: WorkspaceContext, announcement_id: uuid.UUID) -> None:
    row = session.get(Announcement, announcement_id)
    if (
        row is None
        or row.workspace_id not in (None, ctx.workspace_id)
        or not _sees(row, ctx.user.id, ctx.role)
    ):
        raise NotFound("公告不存在", code="announcement_not_found")
    if session.get(AnnouncementRead, (announcement_id, ctx.user.id)) is None:
        session.add(AnnouncementRead(announcement_id=announcement_id, user_id=ctx.user.id))
        session.flush()


def _audience_label(session: Session, row: Announcement) -> str:
    if row.workspace_id is None:
        return "所有用户"
    if row.user_ids is not None:
        ids = [uuid.UUID(u) for u in row.user_ids]
        names = identity.display_names(session, ids)
        shown = [names[i] for i in ids if i in names][:3]
        more = f" 等 {len(ids)} 人" if len(ids) > len(shown) else ""
        return "指定成员：" + "、".join(shown) + more
    if row.min_role is not None:
        return f"{ROLE_LABELS[Role(row.min_role)]}及以上"
    return "全体成员"


def _admin_out(
    session: Session, rows: list[Announcement], reader_id: uuid.UUID
) -> list[AnnouncementAdminOut]:
    now = utcnow()
    ids = [r.id for r in rows]
    counts = (
        dict(
            session.execute(
                select(AnnouncementRead.announcement_id, func.count())
                .where(AnnouncementRead.announcement_id.in_(ids))
                .group_by(AnnouncementRead.announcement_id)
            ).all()
        )
        if ids
        else {}
    )
    read = _read_ids(session, reader_id, ids)
    return [
        AnnouncementAdminOut(
            **_announcement_out(r, r.id in read or r.created_by == reader_id).model_dump(),
            status=cast(Any, _status(r, now)),
            min_role=cast(Any, r.min_role),
            user_ids=[uuid.UUID(u) for u in r.user_ids] if r.user_ids is not None else None,
            audience_label=_audience_label(session, r),
            read_count=counts.get(r.id, 0),
            created_at=r.created_at,
            updated_at=r.updated_at,
        )
        for r in rows
    ]


def _fill(row: Announcement, data: AnnouncementIn, now: datetime) -> None:
    starts = data.starts_at or (row.starts_at if row.id and row.starts_at <= now else now)
    if data.ends_at is not None and data.ends_at <= starts:
        raise InvalidAnnouncement("结束时间要晚于开始时间", details={"field": "ends_at"})
    row.title = data.title.strip()
    row.body = data.body.strip()
    row.level = data.level
    row.display = data.display
    row.link = data.link.strip()
    row.link_label = data.link_label.strip() if row.link else ""
    row.pinned = data.pinned
    row.starts_at = starts
    row.ends_at = data.ends_at
    row.updated_at = now
    if not row.title:
        raise InvalidAnnouncement("公告需要标题", details={"field": "title"})


def _workspace_audience(
    session: Session, ctx: WorkspaceContext, row: Announcement, data: AnnouncementIn
) -> None:
    if data.user_ids is not None:
        members = workspace.member_ids(session, ctx.workspace_id)
        strangers = [u for u in data.user_ids if u not in members]
        if strangers:
            raise InvalidAnnouncement("只能发给这个工作区的成员", details={"field": "user_ids"})
        row.user_ids = sorted({str(u) for u in data.user_ids})
        row.min_role = None
    else:
        row.user_ids = None
        row.min_role = data.min_role


def _workspace_announcement(
    session: Session, ctx: WorkspaceContext, announcement_id: uuid.UUID
) -> Announcement:
    row = session.get(Announcement, announcement_id)
    if row is None or row.workspace_id != ctx.workspace_id:
        raise NotFound("公告不存在", code="announcement_not_found")
    return row


def _record(session: Session, ctx: WorkspaceContext, action: str, row: Announcement) -> None:
    audit.record(
        session,
        ctx,
        action,
        target_type="announcement",
        target_id=row.id,
        target_label=row.title,
        details={"display": row.display, "audience": _audience_label(session, row)},
    )


def list_workspace_announcements(session: Session, ctx: WorkspaceContext) -> list[AnnouncementAdminOut]:
    rows = list(
        session.scalars(
            select(Announcement)
            .where(Announcement.workspace_id == ctx.workspace_id)
            .order_by(Announcement.starts_at.desc(), Announcement.id.desc())
            .limit(200)
        ).all()
    )
    return _admin_out(session, rows, ctx.user.id)


def create_workspace_announcement(
    session: Session, ctx: WorkspaceContext, data: AnnouncementIn
) -> AnnouncementAdminOut:
    now = utcnow()
    row = Announcement(
        workspace_id=ctx.workspace_id, created_by=ctx.user.id, author_name=ctx.user.display_name[:80]
    )
    _fill(row, data, now)
    _workspace_audience(session, ctx, row, data)
    session.add(row)
    session.flush()
    _record(session, ctx, "announcement.published", row)
    return _admin_out(session, [row], ctx.user.id)[0]


def update_workspace_announcement(
    session: Session, ctx: WorkspaceContext, announcement_id: uuid.UUID, data: AnnouncementIn
) -> AnnouncementAdminOut:
    row = _workspace_announcement(session, ctx, announcement_id)
    _fill(row, data, utcnow())
    _workspace_audience(session, ctx, row, data)
    session.flush()
    _record(session, ctx, "announcement.updated", row)
    return _admin_out(session, [row], ctx.user.id)[0]


def delete_workspace_announcement(
    session: Session, ctx: WorkspaceContext, announcement_id: uuid.UUID
) -> None:
    row = _workspace_announcement(session, ctx, announcement_id)
    _record(session, ctx, "announcement.withdrawn", row)
    session.delete(row)


def _system_announcement(session: Session, announcement_id: uuid.UUID) -> Announcement:
    row = session.get(Announcement, announcement_id)
    if row is None or row.workspace_id is not None:
        raise NotFound("公告不存在", code="announcement_not_found")
    return row


def _system_only(data: AnnouncementIn) -> None:
    if data.user_ids is not None or data.min_role is not None:
        raise InvalidAnnouncement("系统公告发给这台服务器上的所有用户，不能按角色或成员筛选")


def list_system_announcements(session: Session, actor: UserOut) -> list[AnnouncementAdminOut]:
    rows = list(
        session.scalars(
            select(Announcement)
            .where(Announcement.workspace_id.is_(None))
            .order_by(Announcement.starts_at.desc(), Announcement.id.desc())
            .limit(200)
        ).all()
    )
    return _admin_out(session, rows, actor.id)


def create_system_announcement(
    session: Session, actor: UserOut, data: AnnouncementIn
) -> AnnouncementAdminOut:
    _system_only(data)
    row = Announcement(workspace_id=None, created_by=actor.id, author_name=actor.display_name[:80])
    _fill(row, data, utcnow())
    session.add(row)
    session.flush()
    return _admin_out(session, [row], actor.id)[0]


def update_system_announcement(
    session: Session, actor: UserOut, announcement_id: uuid.UUID, data: AnnouncementIn
) -> AnnouncementAdminOut:
    _system_only(data)
    row = _system_announcement(session, announcement_id)
    _fill(row, data, utcnow())
    session.flush()
    return _admin_out(session, [row], actor.id)[0]


def delete_system_announcement(session: Session, announcement_id: uuid.UUID) -> None:
    session.delete(_system_announcement(session, announcement_id))


# ---------------------------------------------------------------- digests and sending

BUTTON = (
    "display:inline-block;padding:10px 18px;border-radius:8px;background:#FB9678;color:#ffffff;"
    "text-decoration:none;font-weight:600"
)
MUTED = "color:#6b7280;font-size:13px"


def _e(text: str) -> str:
    return html.escape(text, quote=True)


def _page(body: str) -> str:
    return (
        '<!doctype html><html><body style="margin:0;padding:24px;background:#f6f7f9;'
        "font-family:-apple-system,BlinkMacSystemFont,Segoe UI,PingFang SC,Microsoft YaHei,sans-serif;"
        'color:#1f2937">'
        '<div style="max-width:560px;margin:0 auto;background:#ffffff;border-radius:12px;padding:24px">'
        f"{body}"
        f'<p style="{MUTED};margin-top:24px">这封邮件由 ThingPrism 发送。</p></div></body></html>'
    )


def _digest(
    site: str,
    workspace_id: uuid.UUID,
    workspace_name: str,
    user_name: str,
    events: list[NotificationEvent],
    more: int,
) -> tuple[str, str, str]:
    total = len(events) + more
    subject = events[0].title if total == 1 else f"{total} 件事需要你留意"
    subject = f"[{workspace_name}] {subject}"[:200]
    lines = [f"{user_name}，你好：", "", f"工作区「{workspace_name}」有 {total} 件事需要你留意：", ""]
    items = []
    for event in events:
        url = f"{site}{event.link}" if site and event.link else ""
        lines.append(f"• {event.title}")
        if event.detail:
            lines.append(f"  {event.detail}")
        if url:
            lines.append(f"  {url}")
        lines.append("")
        title = f'<a href="{_e(url)}" style="color:#1f2937">{_e(event.title)}</a>' if url else _e(event.title)
        detail = f'<div style="{MUTED}">{_e(event.detail)}</div>' if event.detail else ""
        items.append(f'<li style="margin:0 0 12px">{title}{detail}</li>')
    if more:
        lines += [f"还有 {more} 件，打开 ThingPrism 查看。", ""]
        items.append(f'<li style="{MUTED}">还有 {more} 件，打开 ThingPrism 查看。</li>')
    prefs = f"{site}/w/{workspace_id}/settings/notifications" if site else ""
    lines.append("不想收某类提醒，可以在「设置 → 通知」里关掉" + (f"：{prefs}" if prefs else "。"))
    body = (
        f"<p>{_e(user_name)}，你好：</p><p>工作区「{_e(workspace_name)}」有 {total} 件事需要你留意：</p>"
        f'<ul style="padding-left:18px">{"".join(items)}</ul>'
        f'<p style="{MUTED}">不想收某类提醒，可以在'
        + (f'<a href="{_e(prefs)}" style="color:#6b7280">「设置 → 通知」</a>' if prefs else "「设置 → 通知」")
        + "里关掉。</p>"
    )
    return subject, "\n".join(lines) + "\n", _page(body)


def compose_digests(session: Session, now: datetime, delay: timedelta) -> int:
    """One mail per member whose oldest waiting event is ``delay`` old. Returns how many mails."""
    pending = session.execute(
        select(
            NotificationEvent.workspace_id, NotificationEvent.user_id, func.min(NotificationEvent.created_at)
        )
        .where(NotificationEvent.mail_id.is_(None))
        .group_by(NotificationEvent.workspace_id, NotificationEvent.user_id)
    ).all()
    made = 0
    for workspace_id, user_id, oldest in pending:
        if oldest > now - delay:
            continue
        waiting = NotificationEvent.workspace_id == workspace_id, NotificationEvent.user_id == user_id
        settings = _settings(session, workspace_id)
        user = identity.users_by_id(session, [user_id]).get(user_id)
        if settings is None or not settings.enabled or user is None:
            # Mail was turned off since; these are stale now.
            session.execute(delete(NotificationEvent).where(*waiting, NotificationEvent.mail_id.is_(None)))
            continue
        events = list(
            session.scalars(
                select(NotificationEvent)
                .where(*waiting, NotificationEvent.mail_id.is_(None))
                .order_by(NotificationEvent.created_at)
            ).all()
        )
        shown, more = events[:DIGEST_LIMIT], max(0, len(events) - DIGEST_LIMIT)
        subject, text, body = _digest(
            settings.site_url,
            workspace_id,
            workspace.workspace_name(session, workspace_id),
            user.display_name,
            shown,
            more,
        )
        with session.begin_nested() as nested:
            message = OutboundMail(
                workspace_id=workspace_id,
                user_id=user_id,
                to_address=user.email,
                kind="digest",
                subject=subject,
                body_text=text,
                body_html=body,
                next_attempt_at=now,
            )
            session.add(message)
            session.flush()
            claimed = cast(
                CursorResult[tuple[()]],
                session.execute(
                    update(NotificationEvent)
                    .where(
                        NotificationEvent.id.in_([e.id for e in events]), NotificationEvent.mail_id.is_(None)
                    )
                    .values(mail_id=message.id)
                    .execution_options(synchronize_session=False)
                ),
            ).rowcount
            if claimed != len(events):  # another process got there first
                nested.rollback()
                continue
        made += 1
    return made


def release_stuck(session: Session, now: datetime) -> None:
    """Mail left ``sending`` by a process that stopped goes back to the queue."""
    session.execute(
        update(OutboundMail)
        .where(OutboundMail.status == "sending", OutboundMail.next_attempt_at < now - STUCK_AFTER)
        .values(status="queued")
    )


def claim_due(session: Session, now: datetime, limit: int = 20) -> list[uuid.UUID]:
    ids = session.scalars(
        select(OutboundMail.id)
        .where(OutboundMail.status == "queued", OutboundMail.next_attempt_at <= now)
        .order_by(OutboundMail.next_attempt_at)
        .limit(limit)
    ).all()
    claimed = []
    for mail_id in ids:
        result = cast(
            CursorResult[tuple[()]],
            session.execute(
                update(OutboundMail)
                .where(OutboundMail.id == mail_id, OutboundMail.status == "queued")
                .values(status="sending", next_attempt_at=now)
            ),
        )
        if result.rowcount:
            claimed.append(mail_id)
    return claimed


def prepare(session: Session, mail_id: uuid.UUID, box: SecretBox) -> tuple[mail.Server, mail.Mail] | None:
    """What to send for a claimed mail, or ``None`` (and the mail failed) when it cannot be sent."""
    row = session.get(OutboundMail, mail_id)
    if row is None or row.status != "sending":
        return None
    settings = _settings(session, row.workspace_id)
    if settings is None or not settings.enabled:
        row.status, row.last_error = "failed", "邮件服务已关闭"
        return None
    try:
        server = _server(settings, box)
    except AppError as exc:
        row.status, row.last_error = "failed", str(exc)[:300]
        return None
    return server, mail.Mail(to=row.to_address, subject=row.subject, text=row.body_text, html=row.body_html)


def finish(session: Session, mail_id: uuid.UUID, error: mail.MailError | None, now: datetime) -> None:
    row = session.get(OutboundMail, mail_id)
    if row is None or row.status != "sending":
        return
    row.attempts += 1
    if error is None:
        row.status, row.sent_at, row.last_error = "sent", now, None
        return
    row.last_error = error.message[:300]
    if row.attempts >= MAX_ATTEMPTS or error.code in PERMANENT:
        row.status = "failed"
    else:
        row.status = "queued"
        row.next_attempt_at = now + RETRY_AFTER[min(row.attempts, len(RETRY_AFTER)) - 1]
