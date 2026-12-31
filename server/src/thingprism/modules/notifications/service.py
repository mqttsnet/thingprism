"""Notifications, announcements and mail.

- **Notifications** are things one member should know about (an account to sign in again, a pool that is
  used up). Other modules send them with ``notify`` or ``notify_admins`` in the transaction that records
  the change; member events come from the audit log (``audit.subscribe``). Every one lands in the
  member's inbox; the app polls ``pulse`` and pops up the categories the member did not mute.
- **Mail** is one more channel: while the workspace has mail turned on, each member's notifications
  also wait ``delay`` and go out together in one digest, so a burst of problems is one message. The
  ``Mailer`` thread sends queued mail outside any transaction and retries a few times.
- **Announcements** are notices with a lifetime, from workspace admins (to the workspace, a role or
  some members) and from super admins (to everyone on this server).

"""

import uuid
from collections.abc import Callable, Collection, Iterable
from datetime import datetime, timedelta
from typing import Any, Literal, cast

from sqlalchemy import ColumnElement, CursorResult, and_, delete, func, or_, select, update
from sqlalchemy.orm import Session

from thingprism.core import live
from thingprism.core.crypto import SecretBox, SecretUnreadable
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict, NotFound
from thingprism.core.reasons import reason, register_reasons, word
from thingprism.core.schemas import Reason
from thingprism.integrations import mail
from thingprism.integrations.web import AddressRule
from thingprism.modules.audit import service as audit
from thingprism.modules.audit.schemas import Recorded
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import UserOut
from thingprism.modules.updates import service as updates
from thingprism.modules.updates.schemas import UpdateRelease
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import ROLE_LABELS, ROLE_RANK, Role
from thingprism.modules.workspace.service import WorkspaceContext

from . import choices, letters, places
from . import lines as lines  # every line a card can say
from .models import (
    Announcement,
    AnnouncementRead,
    MailSettings,
    Notification,
    NotificationEvent,
    OutboundMail,
)
from .schemas import (
    LOOKED_AFTER,
    AnnouncementAdminOut,
    AnnouncementIn,
    AnnouncementOut,
    Card,
    CardAction,
    Category,
    ClearIn,
    Level,
    MailDelivery,
    MailSettingsIn,
    MailSettingsOut,
    MailTest,
    MailTestResult,
    MarkRead,
    NotificationOut,
    NotificationPage,
    NotificationPreferences,
    OutboundMailOut,
    PopUp,
    PreferencesUpdate,
    Pulse,
    PulseIn,
    UnreadCount,
)

MAX_ATTEMPTS = 5
RETRY_AFTER = (timedelta(minutes=1), timedelta(minutes=5), timedelta(minutes=15), timedelta(hours=1))
STUCK_AFTER = timedelta(minutes=10)
DIGEST_LIMIT = 30
PERMANENT = {"recipient_refused"}
KEEP_READ = timedelta(days=90)
KEEP_UNREAD = timedelta(days=365)
POP_UP_MOST = 10
SETTLED_MOST = 200
AWAY_AFTER = places.AWAY_AFTER
last_active = places.last_active


Status = Literal["queued", "sending", "sent", "failed"]

register_reasons(
    {
        "mail_off": (
            "这个工作区还没有启用发信邮箱，请先在「设置 → 管理 → 发信邮箱」里配置",
            "This workspace sends no mail yet. Set it up under Settings → Administration → Outgoing mail",
        ),
        "mail_no_site": (
            "发信邮箱里还没有填写站点地址，邮件里的邀请链接需要它",
            "Outgoing mail has no address of this site yet, which the link in an invitation needs",
        ),
        "mail_switched_off": ("发信邮箱已关闭", "Outgoing mail was switched off"),
        "mail_address_needs_password": (
            "换到另一个邮件服务器或去掉加密，要把密码再填一次：密码只发给填它时的那个服务器",
            "For another mail server, or without encryption, enter the password again: it is sent only to"
            " the server it was entered for",
        ),
        "mail_password_unreadable": (
            "邮件密码无法解密（服务密钥可能已更换），请在「设置 → 管理 → 发信邮箱」里重新填写",
            "The mail password cannot be read (the service key may have changed). Enter it again under"
            " Settings → Administration → Outgoing mail",
        ),
        "announcement_ends_first": ("结束时间要晚于开始时间", "The end has to be later than the beginning"),
        "announcement_no_title": ("公告需要标题", "An announcement needs a title"),
        "announcement_strangers": (
            "只能发给这个工作区的成员",
            "Only members of this workspace can get it",
        ),
        "announcement_for_all": (
            "系统公告发给这台服务器上的所有用户，不能按角色或成员筛选",
            "A system announcement goes to everybody on this server, not to a role or some members",
        ),
        "note_member_joined": ("{name} 通过邀请加入了工作区", "{name} joined the workspace by invitation"),
        "note_role_changed": (
            "{actor} 改了你在工作区「{workspace}」的角色",
            "{actor} changed your role in the workspace “{workspace}”",
        ),
        "note_role_owner": ("角色：所有者", "Role: owner"),
        "note_role_admin": ("角色：管理员", "Role: admin"),
        "note_role_member": ("角色：成员", "Role: member"),
        "note_role_viewer": ("角色：只读", "Role: viewer"),
        "note_exported": ("{name} 导出了 {count} 个账号", "{name} exported {count} accounts"),
        "note_exported_names": ("{accounts}", "{accounts}"),
        "note_exported_keys": ("{accounts}。文件里有 API Key", "{accounts}. The file holds API keys"),
        "note_update": ("ThingPrism {version} 可以更新了", "ThingPrism {version} is available"),
        "note_update_how": (
            "到「设置 → 关于」看更新内容和升级方法",
            "See what is new and how to update in Settings → About",
        ),
    }
)


class MailFailed(AppError):
    status = 400
    code = "mail_failed"


class MailNotReady(Conflict):
    code = "mail_off"


class InvalidAnnouncement(AppError):
    status = 422
    code = "announcement_no_title"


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
    elif data.password is None and not _keeps_password(row, data):
        row.password_sealed = None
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


def _keeps_password(row: MailSettings, data: MailSettingsIn) -> bool:
    """The saved password goes only where it was meant to go, and never less protected than before: whoever
    changes the form may be somebody who does not know it."""
    moved = (data.host.strip().lower(), data.port) != (row.host.lower(), row.port)
    bare = data.security == "none" and row.security != "none"
    if not row.password_sealed or not (moved or bare):
        return True
    if data.username.strip():
        raise MailNotReady.because(reason("mail_address_needs_password"))
    return False  # nobody signs in there, so there is nothing to keep it for


def _password(row: MailSettings, box: SecretBox) -> str | None:
    if not row.password_sealed:
        return None
    try:
        return box.open(row.password_sealed, context=_context(row.workspace_id))
    except SecretUnreadable:
        raise MailNotReady.because(reason("mail_password_unreadable")) from None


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


def send_test(
    session: Session, ctx: WorkspaceContext, data: MailTest, box: SecretBox, rule: AddressRule
) -> MailTestResult:
    """Send one message with the settings in the form, saved or not. Waits for the mail server."""
    form = data.settings
    password = form.password
    if password is None:
        saved = _settings(session, ctx.workspace_id)
        if saved is not None:
            password = _password(saved, box) if _keeps_password(saved, form) else None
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
    letter = letters.test(
        letters.language_of(ctx.user.language), user=ctx.user.display_name, workspace=workspace_name
    )
    try:
        message = mail.Mail(to=data.to, subject=letter.subject, text=letter.text, html=letter.html)
        mail.send(server, message, rule=rule)
    except mail.MailError as exc:
        raise MailFailed.because(exc.reason, details={"detail": exc.detail}) from None
    return MailTestResult(sent_to=data.to)


def password_link_mail(user: UserOut, *, by: str, link: str, hours: int) -> mail.Mail:
    """For the installation's own mail server, as the one below: no workspace writes to people about their
    sign-in."""
    language = letters.language_of(user.language)
    return _mail(user, letters.password_link(language, user=user.display_name, by=by, link=link, hours=hours))


def sign_in_changed_mail(user: UserOut, *, by: str, what: str) -> mail.Mail:
    language = letters.language_of(user.language)
    return _mail(user, letters.sign_in_changed(language, user=user.display_name, by=by, what=what))


def _mail(user: UserOut, letter: letters.Letter) -> mail.Mail:
    return mail.Mail(to=user.email, subject=letter.subject, text=letter.text, html=letter.html)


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
            error=r.error,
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
        raise MailNotReady.because(reason("mail_off"))
    if not row.site_url:
        raise MailNotReady.because(reason("mail_no_site"))
    name = workspace.workspace_name(session, ctx.workspace_id)
    link = f"{row.site_url}/invite/{token}"
    days = max(1, round((expires_at - utcnow()) / timedelta(days=1)))
    # Whoever is invited has no account yet, so nobody knows their language: the inviter's is the best guess.
    letter = letters.invitation(
        letters.language_of(ctx.user.language),
        inviter=ctx.user.display_name,
        workspace=name,
        role=role,
        link=link,
        days=days,
    )
    session.add(
        OutboundMail(
            workspace_id=ctx.workspace_id,
            to_address=email,
            kind="invitation",
            ref_id=invitation_id,
            subject=letter.subject,
            body_text=letter.text,
            body_html=letter.html,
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
        r.ref_id: MailDelivery(status=cast(Status, r.status), error=r.error, sent_at=r.sent_at)
        for r in rows
        if r.ref_id
    }


# ---------------------------------------------------------------- preferences


def get_preferences(session: Session, ctx: WorkspaceContext) -> NotificationPreferences:
    return choices.read(session, ctx, mail_enabled=mail_enabled(session, ctx.workspace_id))


def update_preferences(
    session: Session, ctx: WorkspaceContext, data: PreferencesUpdate
) -> NotificationPreferences:
    choices.update(session, ctx, data)
    return get_preferences(session, ctx)


# ---------------------------------------------------------------- notifications


def _said(title: Reason, detail: Reason | None) -> dict[str, Any]:
    return {
        "title": title.text[:200],
        "title_reason": title,
        "detail": detail.text[:500] if detail else "",
        "detail_reason": detail,
    }


def still_unread(session: Session, ids: Collection[uuid.UUID]) -> list[Notification]:
    """Those of the notifications that nobody has read, deleted or let expire since."""
    return list(
        session.scalars(
            select(Notification).where(Notification.id.in_(set(ids)), Notification.read_at.is_(None))
        )
    )


def title_of(row: Notification, language: str) -> str:
    """Its title in a language of ``language_of``, for a way that does not pass through the web app."""
    return letters.sentence(row.title, row.title_reason, language)


language_of = letters.language_of


def _changed(session: Session, workspace_id: uuid.UUID | None, user_id: uuid.UUID | None = None) -> None:
    """Their pages look again: one person's, or everybody's in the workspace (or on the whole server)."""
    for ws in [workspace_id] if workspace_id is not None else workspace.workspace_ids(session):
        live.changed(session, ws, "notifications", permission=None, user_id=user_id)


NotifiedHandler = Callable[[Session, Notification], None]
_on_notified: list[NotifiedHandler] = []


def on_notified(handler: NotifiedHandler) -> NotifiedHandler:
    """``handler(session, notification)`` for every new line in somebody's inbox, in the transaction that
    writes it: another way to reach that person starts here."""
    _on_notified.append(handler)
    return handler


def notify(
    session: Session,
    workspace_id: uuid.UUID,
    user_ids: Iterable[uuid.UUID | None],
    category: Category,
    *,
    title: Reason,
    detail: Reason | None = None,
    link: str = "",
    ref_id: uuid.UUID | None = None,
    level: Level = "info",
    matter: str | None = None,
    in_front: bool = False,
    card: Card | None = None,
) -> int:
    """Tell each of ``user_ids`` who is a member: always in their inbox, by mail too while the
    workspace sends mail and they did not turn ``category`` off. Returns how many were told.

    ``card`` is what the screen shows; ``title`` is the whole sentence for mail and forwarding, which have
    no room for a card. Whoever tells somebody of something gives both (``test_every_notice_has_a_card``).
    All of ``user_ids`` get the same card: it holds nothing that one of them may not know.
    ``matter`` is the id of the to-do it is about (``proxy:<id>``): nobody is told of it a second time
    before ``settle`` was called for it, however often it is noticed and whatever was restarted.
    ``in_front``: it is about a window they are looking at right now, so nothing pops up."""
    wanted = {u for u in user_ids if u}
    if not wanted:
        return 0
    people = wanted & workspace.member_ids(session, workspace_id).keys()
    if matter is not None and people:
        people -= _still_open(session, workspace_id, matter)
    if not people:
        return 0
    preferences = choices.of_people(session, workspace_id, people)
    by_mail = mail_enabled(session, workspace_id)
    now = utcnow()
    said = {**_said(title, detail), "link": link[:300], "ref_id": ref_id, "matter": matter}
    for user_id in sorted(people):
        chosen = preferences.get(user_id)
        seen = in_front and (chosen is None or chosen.quiet_in_front)
        row = Notification(
            workspace_id=workspace_id,
            user_id=user_id,
            category=category.value,
            level=level,
            shown_at=now if seen else None,
            card=card,
            **said,
        )
        session.add(row)
        _changed(session, workspace_id, user_id)
        if _on_notified:
            session.flush()
            for handler in _on_notified:
                handler(session, row)
        if by_mail and not seen and choices.choice(chosen, category).email:
            session.add(
                NotificationEvent(workspace_id=workspace_id, user_id=user_id, category=category.value, **said)
            )
    return len(people)


def _still_open(session: Session, workspace_id: uuid.UUID, matter: str) -> set[uuid.UUID]:
    """Who was told of it and has not heard yet that it is settled."""
    return set(
        session.scalars(
            select(Notification.user_id).where(
                Notification.workspace_id == workspace_id,
                Notification.matter == matter,
                Notification.settled_at.is_(None),
            )
        )
    )


def settle(session: Session, workspace_id: uuid.UUID, matter: str) -> None:
    """The matter needs nobody any more: the window goes on, the proxy is back, the account is signed in.
    What was said about it counts as read, a system notification of it goes, and it is neither mailed nor
    forwarded. When it happens again, it is told again."""
    _settle(session, workspace_id, Notification.matter == matter, NotificationEvent.matter == matter)


def settle_about(session: Session, workspace_id: uuid.UUID, ref_id: uuid.UUID) -> None:
    """The thing itself is gone (an account, proxy, pool or window was deleted). What was said about it stays
    in the inbox under the name it had, with nothing to press."""
    _settle(session, workspace_id, Notification.ref_id == ref_id, NotificationEvent.ref_id == ref_id)


def over(session: Session, workspace_id: uuid.UUID, category: Category, ref_id: uuid.UUID) -> None:
    """What was said about it in this category is no longer so, and ``quiet_for`` begins anew: the next time
    is another time (a quota that has been filled up runs low again)."""
    said = and_(Notification.ref_id == ref_id, Notification.category == category.value)
    mailed = and_(NotificationEvent.ref_id == ref_id, NotificationEvent.category == category.value)
    _settle(session, workspace_id, said, mailed)


def _settle(
    session: Session, workspace_id: uuid.UUID, said: ColumnElement[bool], mailed: ColumnElement[bool]
) -> None:
    open_ones = Notification.workspace_id == workspace_id, said, Notification.settled_at.is_(None)
    people = set(session.scalars(select(Notification.user_id).where(*open_ones)))
    if not people:
        return
    now = utcnow()
    session.execute(
        update(Notification)
        .where(*open_ones)
        .values(settled_at=now, read_at=func.coalesce(Notification.read_at, now))
        .execution_options(synchronize_session="fetch")
    )
    session.execute(
        delete(NotificationEvent).where(
            NotificationEvent.workspace_id == workspace_id, mailed, NotificationEvent.mail_id.is_(None)
        )
    )
    for user_id in sorted(people):
        _changed(session, workspace_id, user_id)


def notify_users(
    session: Session,
    user_ids: Iterable[uuid.UUID | None],
    category: Category,
    *,
    title: Reason,
    detail: Reason | None = None,
    link: str = "",
    ref_id: uuid.UUID | None = None,
    level: Level = "info",
    card: Card | None = None,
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
                **_said(title, detail),
                card=card,
                link=link[:300],
                ref_id=ref_id,
            )
        )
        _changed(session, None, user_id)
    return len(people)


def notify_superadmins(
    session: Session,
    category: Category,
    *,
    title: Reason,
    detail: Reason | None = None,
    link: str = "",
    ref_id: uuid.UUID | None = None,
    level: Level = "info",
    card: Card | None = None,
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
        card=card,
    )


def _looking_after(session: Session, workspace_id: uuid.UUID, category: Category) -> set[uuid.UUID | None]:
    right = LOOKED_AFTER[category]
    return {
        user_id for user_id, held in workspace.held_by_all(session, workspace_id).items() if right in held
    }


def notify_admins(
    session: Session,
    workspace_id: uuid.UUID,
    category: Category,
    *,
    title: Reason,
    detail: Reason | None = None,
    link: str = "",
    ref_id: uuid.UUID | None = None,
    level: Level = "info",
    matter: str | None = None,
    quiet_for: timedelta | None = None,
    owner_id: uuid.UUID | None = None,
    but_not: uuid.UUID | None = None,
    card: Card | None = None,
) -> int:
    """``notify`` for whoever looks after the matter: who has the right to in this workspace
    (``LOOKED_AFTER``), or only ``owner_id`` when it belongs to one person (their own account or pool).
    ``but_not`` is left out. With ``quiet_for``, somebody who was told the same thing (category and
    ``ref_id``) that recently is not told again, so a state that is checked every few minutes is reported
    once, unless it was ``over`` in between. What has a ``matter`` and comes and goes is still held back."""
    theirs = {owner_id} if owner_id is not None else _looking_after(session, workspace_id, category)
    people = theirs - {but_not}
    if quiet_for is not None and ref_id is not None:
        told = select(Notification.user_id).where(
            Notification.workspace_id == workspace_id,
            Notification.ref_id == ref_id,
            Notification.category == category.value,
            Notification.created_at > utcnow() - quiet_for,
        )
        if matter is None:
            told = told.where(Notification.settled_at.is_(None))
        people -= set(session.scalars(told))
    return notify(
        session,
        workspace_id,
        people,
        category,
        title=title,
        detail=detail,
        link=link,
        ref_id=ref_id,
        level=level,
        matter=matter,
        card=card,
    )


def on_audit(session: Session, event: Recorded) -> None:
    """Turn the audit events about members into notifications."""
    if event.action not in WATCHED:
        return
    ws = event.workspace_id
    details = event.details
    if event.action == "account.exported":
        if details.get("locked"):
            _exported(session, event)
        return
    label = event.target_label or "未命名"
    if event.action == "member.joined":
        role = details.get("role")
        known = role in Role._value2member_map_
        line = reason("line_joined", role=word(f"role_{role}")) if known else reason("line_joined_only")
        notify(
            session,
            ws,
            _looking_after(session, ws, Category.MEMBER_JOINED) - {event.target_id},
            Category.MEMBER_JOINED,
            title=reason("note_member_joined", name=label),
            detail=reason(f"note_role_{role}") if known else None,
            link=f"/w/{ws}/settings/team",
            ref_id=event.target_id,
            card=Card(kind="person", name=label, line=line),
        )
    elif event.target_id and event.target_id != event.actor_id:
        after = details.get("to")
        if after not in Role._value2member_map_:
            return
        name = workspace.workspace_name(session, ws)
        notify(
            session,
            ws,
            [event.target_id],
            Category.MEMBERSHIP,
            title=reason("note_role_changed", workspace=name, actor=event.actor_name),
            detail=reason(f"note_role_{after}"),
            link=f"/w/{ws}",
            ref_id=event.target_id,
            card=Card(
                kind="workspace",
                name=name,
                line=reason("line_role", actor=event.actor_name, role=word(f"role_{after}")),
            ),
        )


def _exported(session: Session, event: Recorded) -> None:
    """The other owners hear at once that accounts have left, with their keys, in a file."""
    names = [str(name) for name in event.details.get("accounts") or []]
    shown = " · ".join(names[:NAMES_SHOWN]) + (" …" if len(names) > NAMES_SHOWN else "")
    code = "note_exported_keys" if event.details.get("keys") else "note_exported_names"
    count = int(event.details.get("count") or 0)
    line = "line_exported_keys" if event.details.get("keys") else "line_exported"
    owners = set(workspace.member_ids(session, event.workspace_id, Role.OWNER))
    notify(
        session,
        event.workspace_id,
        owners - {event.actor_id},
        Category.ACCOUNTS_EXPORTED,
        title=reason("note_exported", name=event.actor_name, count=count),
        detail=reason(code, accounts=shown) if shown else None,
        link=f"/w/{event.workspace_id}/settings/logs?tab=operations",
        level="warning",
        card=Card(
            kind="person",
            name=event.actor_name,
            line=reason(line, count=count),
            actions=[CardAction(do="see_log")],
        ),
    )


NAMES_SHOWN = 3
WATCHED = {"member.joined", "member.role_changed", "account.exported"}

audit.subscribe(on_audit)


def on_new_release(session: Session, release: UpdateRelease) -> None:
    """A newer ThingPrism is out: tell the super admins, in every workspace. The update check
    announces each release once and leaves out the ones they chose to skip."""
    notify_superadmins(
        session,
        Category.SYSTEM_UPDATE,
        title=reason("note_update", version=release.version),
        detail=reason("note_update_how"),
        link="/w/-/settings/about",
        card=Card(
            kind="release",
            name=f"ThingPrism {release.version}",
            line=reason("line_update"),
            actions=[CardAction(do="see_update")],
        ),
    )


updates.on_new_release(on_new_release)


# ---------------------------------------------------------------- inbox


def _of_person(ctx: WorkspaceContext) -> tuple[ColumnElement[bool], ...]:
    """This member's notifications in this workspace, and their server-wide ones."""
    return (
        Notification.user_id == ctx.user.id,
        or_(Notification.workspace_id == ctx.workspace_id, Notification.workspace_id.is_(None)),
    )


def _mine(ctx: WorkspaceContext) -> tuple[ColumnElement[bool], ...]:
    """Those of them that they have not put away."""
    return *_of_person(ctx), Notification.cleared_at.is_(None)


def _card_out(row: Notification) -> Card | None:
    """Once it is settled there is nothing left to press."""
    if row.card is None or row.settled_at is None:
        return row.card
    return row.card.model_copy(update={"actions": []})


def _notification_out(row: Notification) -> NotificationOut:
    return NotificationOut(
        id=row.id,
        category=Category(row.category),
        level=cast(Level, row.level),
        card=_card_out(row),
        title=row.title,
        title_reason=row.title_reason,
        detail=row.detail,
        detail_reason=row.detail_reason,
        link=row.link,
        ref_id=row.ref_id,
        matter=row.matter,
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
    _changed(session, ctx.workspace_id, ctx.user.id)
    return UnreadCount(unread=unread_count(session, ctx))


def clear(session: Session, ctx: WorkspaceContext, data: ClearIn) -> UnreadCount:
    """Put away everything up to the newest one they have seen. What still has to be done stands in the
    to-dos, which this does not touch."""
    _put_away(session, *_mine(ctx), Notification.id <= data.up_to)
    _changed(session, ctx.workspace_id, ctx.user.id)
    return UnreadCount(unread=unread_count(session, ctx))


def delete_notification(session: Session, ctx: WorkspaceContext, notification_id: uuid.UUID) -> None:
    """Doing it twice, here and on another computer, is as good as once."""
    row = session.get(Notification, notification_id)
    if row is None or row.workspace_id not in (None, ctx.workspace_id) or row.user_id != ctx.user.id:
        raise NotFound("通知不存在", code="notification_not_found")
    _put_away(session, Notification.id == notification_id, Notification.cleared_at.is_(None))
    _changed(session, ctx.workspace_id, ctx.user.id)


def _put_away(session: Session, *which: ColumnElement[bool]) -> None:
    now = utcnow()
    session.execute(
        update(Notification)
        .where(*which)
        .values(cleared_at=now, read_at=func.coalesce(Notification.read_at, now))
        .execution_options(synchronize_session=False)
    )


def pulse(session: Session, ctx: WorkspaceContext, data: PulseIn) -> Pulse:
    """How things stand, and what to pop up at ``data.place``. Without ``after`` (the app just opened)
    nothing does: what happened before is in the list."""
    now = utcnow()
    if data.place is not None:
        places.here(session, ctx.user.id, data.place, now)
    newest = select(Notification.id).where(*_mine(ctx)).order_by(Notification.id.desc()).limit(1)
    return Pulse(
        unread=unread_count(session, ctx),
        pop_up=_pop_up(session, ctx, data, now),
        settled=_settled(session, ctx, now) if data.after is not None else [],
        cursor=session.scalar(newest),
        announcements=visible_announcements(session, ctx),
    )


def _pop_up(session: Session, ctx: WorkspaceContext, data: PulseIn, now: datetime) -> list[PopUp]:
    if data.after is None or data.place is None:
        return []
    chosen = choices.of_people(session, ctx.workspace_id, [ctx.user.id]).get(ctx.user.id)
    everywhere = chosen is not None and chosen.everywhere
    if not everywhere and not places.in_use(session, ctx.user.id, data.place, now):
        return []
    query = select(Notification).where(
        *_mine(ctx),
        Notification.id > data.after,
        Notification.created_at > now - places.NEWS_FOR,
        Notification.read_at.is_(None),
    )
    if not everywhere:
        query = query.where(Notification.shown_at.is_(None))
    found = []
    for row in session.scalars(query.order_by(Notification.id.desc()).limit(POP_UP_MOST)).all():
        how = choices.choice(chosen, Category(row.category))
        if not (how.banner or how.sound):
            continue
        first = places.claim(session, row.id, now)  # also where everybody shows it: it was shown, and can go
        if not first and not everywhere:
            continue
        found.append(PopUp(**_notification_out(row).model_dump(), banner=how.banner, sound=how.sound))
    return found[::-1]


def _settled(session: Session, ctx: WorkspaceContext, now: datetime) -> list[uuid.UUID]:
    since = now - places.NEWS_FOR
    lately = (Notification.settled_at > since, Notification.read_at > since, Notification.cleared_at > since)
    query = select(Notification.id).where(*_of_person(ctx), Notification.shown_at.is_not(None), or_(*lately))
    return list(session.scalars(query.order_by(Notification.id.desc()).limit(SETTLED_MOST)))


def prune(session: Session, now: datetime) -> int:
    """Read notifications go after ``KEEP_READ``, any after ``KEEP_UNREAD``."""
    places.prune(session, now)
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
        raise InvalidAnnouncement.because(reason("announcement_ends_first"), details={"field": "ends_at"})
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
        raise InvalidAnnouncement.because(reason("announcement_no_title"), details={"field": "title"})


def _workspace_audience(
    session: Session, ctx: WorkspaceContext, row: Announcement, data: AnnouncementIn
) -> None:
    if data.user_ids is not None:
        members = workspace.member_ids(session, ctx.workspace_id)
        strangers = [u for u in data.user_ids if u not in members]
        if strangers:
            raise InvalidAnnouncement.because(reason("announcement_strangers"), details={"field": "user_ids"})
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
    _changed(session, ctx.workspace_id)
    return _admin_out(session, [row], ctx.user.id)[0]


def update_workspace_announcement(
    session: Session, ctx: WorkspaceContext, announcement_id: uuid.UUID, data: AnnouncementIn
) -> AnnouncementAdminOut:
    row = _workspace_announcement(session, ctx, announcement_id)
    _fill(row, data, utcnow())
    _workspace_audience(session, ctx, row, data)
    session.flush()
    _record(session, ctx, "announcement.updated", row)
    _changed(session, ctx.workspace_id)
    return _admin_out(session, [row], ctx.user.id)[0]


def delete_workspace_announcement(
    session: Session, ctx: WorkspaceContext, announcement_id: uuid.UUID
) -> None:
    row = _workspace_announcement(session, ctx, announcement_id)
    _record(session, ctx, "announcement.withdrawn", row)
    session.delete(row)
    _changed(session, ctx.workspace_id)


def _system_announcement(session: Session, announcement_id: uuid.UUID) -> Announcement:
    row = session.get(Announcement, announcement_id)
    if row is None or row.workspace_id is not None:
        raise NotFound("公告不存在", code="announcement_not_found")
    return row


def _system_only(data: AnnouncementIn) -> None:
    if data.user_ids is not None or data.min_role is not None:
        raise InvalidAnnouncement.because(reason("announcement_for_all"))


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
    _changed(session, None)
    return _admin_out(session, [row], actor.id)[0]


def update_system_announcement(
    session: Session, actor: UserOut, announcement_id: uuid.UUID, data: AnnouncementIn
) -> AnnouncementAdminOut:
    _system_only(data)
    row = _system_announcement(session, announcement_id)
    _fill(row, data, utcnow())
    session.flush()
    _changed(session, None)
    return _admin_out(session, [row], actor.id)[0]


def delete_system_announcement(session: Session, announcement_id: uuid.UUID) -> None:
    session.delete(_system_announcement(session, announcement_id))
    _changed(session, None)


# ---------------------------------------------------------------- digests and sending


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
        if settings is None or not settings.enabled or user is None or not identity.gets_mail(user.email):
            # Mail was turned off since, or there is no address; these are stale now.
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
        letter = letters.digest(
            letters.language_of(user.language),
            site=settings.site_url,
            workspace_id=workspace_id,
            workspace=workspace.workspace_name(session, workspace_id),
            user=user.display_name,
            events=[letters.Event(e.title, e.title_reason, e.detail, e.detail_reason, e.link) for e in shown],
            more=more,
        )
        with session.begin_nested() as nested:
            message = OutboundMail(
                workspace_id=workspace_id,
                user_id=user_id,
                to_address=user.email,
                kind="digest",
                subject=letter.subject,
                body_text=letter.text,
                body_html=letter.html,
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
        row.status, row.error = "failed", reason("mail_switched_off")
        return None
    try:
        server = _server(settings, box)
    except AppError as exc:
        row.status, row.error = "failed", Reason(code=exc.code, text=exc.message, params=exc.params or {})
        return None
    return server, mail.Mail(to=row.to_address, subject=row.subject, text=row.body_text, html=row.body_html)


def finish(session: Session, mail_id: uuid.UUID, error: mail.MailError | None, now: datetime) -> None:
    row = session.get(OutboundMail, mail_id)
    if row is None or row.status != "sending":
        return
    row.attempts += 1
    if error is None:
        row.status, row.sent_at, row.error = "sent", now, None
        return
    row.error = error.reason
    if row.attempts >= MAX_ATTEMPTS or error.code in PERMANENT:
        row.status = "failed"
    else:
        row.status = "queued"
        row.next_attempt_at = now + RETRY_AFTER[min(row.attempts, len(RETRY_AFTER)) - 1]
