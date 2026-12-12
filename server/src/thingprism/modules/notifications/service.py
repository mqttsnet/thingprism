"""Mail: the workspace's outgoing server, invitation mail, and short digests of what members should
hear about (failed publishes, accounts to log in or verify, runners gone offline, new members).

Events come from the audit log (``audit.subscribe``), in the transaction that records them, and only
while the workspace has mail turned on. Each member's events wait ``delay`` and then go out together
in one mail, so a burst of failures is one message. The ``Mailer`` thread sends queued mail outside
any transaction and retries a few times.
"""

import html
import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Literal, cast

from sqlalchemy import CursorResult, delete, func, select, update
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox, SecretUnreadable
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict
from thingprism.integrations import mail
from thingprism.modules.accounts import service as accounts
from thingprism.modules.audit import service as audit
from thingprism.modules.audit.schemas import Recorded
from thingprism.modules.identity import service as identity
from thingprism.modules.platforms import service as platforms
from thingprism.modules.publishing import service as publishing
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import ROLE_LABELS, ROLE_RANK, Role
from thingprism.modules.workspace.service import WorkspaceContext

from .models import MailSettings, NotificationEvent, NotificationPreference, OutboundMail
from .schemas import (
    CATEGORY_LABELS,
    FOR_EVERYONE,
    Category,
    CategoryPreference,
    MailDelivery,
    MailSettingsIn,
    MailSettingsOut,
    MailTest,
    MailTestResult,
    NotificationPreferences,
    OutboundMailOut,
    PreferencesUpdate,
)

MAX_ATTEMPTS = 5
RETRY_AFTER = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15), timedelta(hours=1))
STUCK_AFTER = timedelta(minutes=10)
RUNNER_OFFLINE_AFTER = timedelta(minutes=5)
DIGEST_LIMIT = 30
PERMANENT = {"recipient_refused"}


Status = Literal["queued", "sending", "sent", "failed"]


class MailFailed(AppError):
    status = 400
    code = "mail_failed"


class MailNotReady(Conflict):
    code = "mail_not_configured"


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


def _muted(session: Session, workspace_id: uuid.UUID, user_ids: set[uuid.UUID]) -> dict[uuid.UUID, set[str]]:
    rows = session.scalars(
        select(NotificationPreference).where(
            NotificationPreference.workspace_id == workspace_id, NotificationPreference.user_id.in_(user_ids)
        )
    ).all()
    return {r.user_id: set(r.muted or []) for r in rows}


def get_preferences(session: Session, ctx: WorkspaceContext) -> NotificationPreferences:
    muted = _muted(session, ctx.workspace_id, {ctx.user.id}).get(ctx.user.id, set())
    admin = ROLE_RANK[ctx.role] >= ROLE_RANK[Role.ADMIN]
    categories = [
        CategoryPreference(key=c, label=label, description=description, enabled=c.value not in muted)
        for c, (label, description) in CATEGORY_LABELS.items()
        if admin or c in FOR_EVERYONE
    ]
    return NotificationPreferences(
        email=ctx.user.email, mail_enabled=mail_enabled(session, ctx.workspace_id), categories=categories
    )


def update_preferences(
    session: Session, ctx: WorkspaceContext, data: PreferencesUpdate
) -> NotificationPreferences:
    row = session.get(NotificationPreference, (ctx.workspace_id, ctx.user.id))
    if row is None:
        row = NotificationPreference(workspace_id=ctx.workspace_id, user_id=ctx.user.id)
        session.add(row)
    row.muted = sorted({c.value for c in data.muted})
    row.updated_at = utcnow()
    session.flush()
    return get_preferences(session, ctx)


# ---------------------------------------------------------------- events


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
) -> int:
    """Queue an event for each member who has not turned ``category`` off. Returns how many."""
    wanted = {u for u in user_ids if u}
    if not wanted or not mail_enabled(session, workspace_id):
        return 0
    muted = _muted(session, workspace_id, wanted)
    members = workspace.member_ids(session, workspace_id)
    count = 0
    for user_id in wanted:
        if user_id not in members or category.value in muted.get(user_id, set()):
            continue
        session.add(
            NotificationEvent(
                workspace_id=workspace_id,
                user_id=user_id,
                category=category.value,
                title=title[:200],
                detail=detail[:500],
                link=link[:300],
                ref_id=ref_id,
            )
        )
        count += 1
    return count


def _admins(session: Session, workspace_id: uuid.UUID) -> set[uuid.UUID | None]:
    return set(workspace.member_ids(session, workspace_id, Role.ADMIN))


def on_audit(session: Session, event: Recorded) -> None:
    """Turn the audit events members care about into notifications."""
    action = event.action
    if action not in WATCHED or not mail_enabled(session, event.workspace_id):
        return
    ws = event.workspace_id
    details = event.details
    label = event.target_label or "未命名"
    if action in ("publish.failed", "publish.unknown", "publish.ready"):
        people = _admins(session, ws)
        if event.target_id:
            people.add(publishing.job_creator(session, event.target_id))
        if event.account_id:
            people.add(accounts.account_owner(session, event.account_id))
        where = " · ".join(
            p
            for p in (platforms.platform_name(details.get("platform")), str(details.get("account") or ""))
            if p
        )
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
            detail=" · ".join(p for p in (where, reason) if p),
            link=f"/w/{ws}/publish?job={event.target_id}" if event.target_id else f"/w/{ws}/publish",
            ref_id=event.target_id,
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


WATCHED = {
    "publish.failed",
    "publish.unknown",
    "publish.ready",
    "account.verification_needed",
    "account.login_lost",
    "member.joined",
}

audit.subscribe(on_audit)


def check_runners(session: Session, now: datetime) -> int:
    """Runners offline for a while, once per outage, for workspaces with mail turned on."""
    count = 0
    for workspace_id in session.scalars(
        select(MailSettings.workspace_id).where(MailSettings.enabled.is_(True))
    ):
        for runner_id, name, last_seen in accounts.offline_runners(session, workspace_id, now):
            if now - last_seen < RUNNER_OFFLINE_AFTER:
                continue
            told = session.scalar(
                select(func.count())
                .select_from(NotificationEvent)
                .where(
                    NotificationEvent.ref_id == runner_id,
                    NotificationEvent.category == Category.RUNNER_OFFLINE.value,
                    NotificationEvent.created_at > last_seen,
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
            )
    return count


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
    lines.append("不想收某类提醒，可以在「设置 → 邮件通知」里关掉" + (f"：{prefs}" if prefs else "。"))
    body = (
        f"<p>{_e(user_name)}，你好：</p><p>工作区「{_e(workspace_name)}」有 {total} 件事需要你留意：</p>"
        f'<ul style="padding-left:18px">{"".join(items)}</ul>'
        f'<p style="{MUTED}">不想收某类提醒，可以在'
        + (
            f'<a href="{_e(prefs)}" style="color:#6b7280">「设置 → 邮件通知」</a>'
            if prefs
            else "「设置 → 邮件通知」"
        )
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
