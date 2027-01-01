"""Helping somebody who cannot sign in any more.

A platform admin helps without becoming them: a link goes to the address the person has, and only that person
sees it. What would let the helper in as well, a password they know or two-step turned off, is for super
admins, who run the server. Whatever happens, the person is told that it did and by whom: by mail where the
server sends any, and in their inbox."""

import logging
import uuid
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.errors import BadGateway, Conflict
from thingprism.core.reasons import reason, register_reasons
from thingprism.integrations.mail import Mailer, MailError
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import UserOut
from thingprism.modules.notifications import service as notifications
from thingprism.modules.notifications.schemas import Card, Category

log = logging.getLogger("thingprism")

register_reasons(
    {
        "password_link_no_mail": (
            "这台服务器还不能发邮件，发不了链接。请超级管理员来重置密码，"
            "或者在服务器上运行 thingprism users reset-password",
            "This server cannot send mail, so no link can go out. A super admin can reset the password, "
            "or somebody runs thingprism users reset-password on the server",
        ),
        "password_link_no_address": (
            "这台服务器还没有设置自己的网址（THINGPRISM_PUBLIC_URL），邮件里写不出链接。"
            "请超级管理员设置网址，或者来重置密码",
            "This server does not know its own address (THINGPRISM_PUBLIC_URL), so no mail can hold a link. "
            "A super admin can set it, or reset the password",
        ),
        "note_password_link": (
            "{by} 给你发了一封邮件，里面有设置新密码的链接",
            "{by} has sent you a mail with a link to choose a new password",
        ),
        "note_password_reset": ("{by} 重置了你的密码", "{by} has reset your password"),
        "note_two_step_off": ("{by} 关闭了你的两步验证", "{by} has turned off your two-step verification"),
        "note_not_you": (
            "如果这不是你要的，请马上联系管理员",
            "If you did not ask for this, contact an administrator at once",
        ),
    }
)
Changed = Literal["password", "two_step"]
NOTES: dict[Changed, str] = {"password": "note_password_reset", "two_step": "note_two_step_off"}


def can_send_link(mailer: Mailer | None, public_url: str | None) -> tuple[Mailer, str]:
    """The address comes from the installation's settings, never from the request: whoever asks could write
    another one there, and would get the link."""
    if mailer is None:
        raise Conflict.because(reason("password_link_no_mail"))
    if not public_url:
        raise Conflict.because(reason("password_link_no_address"))
    return mailer, public_url.rstrip("/")


def send_password_link(
    session: Session, actor: UserOut, user_id: uuid.UUID, mailer: Mailer | None, public_url: str | None
) -> datetime:
    """Until when it works. If the mail does not go out, nothing has happened."""
    sender, base = can_send_link(mailer, public_url)
    person, token, until = identity.new_password_link(session, actor, user_id)
    letter = notifications.password_link_mail(
        person,
        by=actor.display_name,
        link=f"{base}/new-password#{token}",
        hours=max(1, round((until - utcnow()) / timedelta(hours=1))),
    )
    try:
        sender.send(letter)
    except MailError as exc:
        log.warning("The link for a new password was not sent (%s): %s", exc.code, exc.detail)
        raise BadGateway("邮件没有发出去，请稍后再试", code="password_link_not_sent") from None
    _tell(session, actor, person, "note_password_link")
    return until


def tell_what_changed(
    session: Session, actor: UserOut, user: UserOut, what: Changed, mailer: Mailer | None
) -> None:
    """After a super admin has done it. A mail that does not go out changes nothing about that."""
    _tell(session, actor, user, NOTES[what])
    if mailer is None:
        return
    try:
        mailer.send(notifications.sign_in_changed_mail(user, by=actor.display_name, what=what))
    except MailError as exc:
        log.warning("Telling a user about their sign-in failed (%s): %s", exc.code, exc.detail)


def _tell(session: Session, actor: UserOut, user: UserOut, code: str) -> None:
    notifications.notify_users(
        session,
        [user.id],
        Category.YOUR_SIGN_IN,
        title=reason(code, by=actor.display_name),
        detail=reason("note_not_you"),
        level="warning",
        card=Card(kind="sign_in", line=reason(code.replace("note_", "line_"), by=actor.display_name)),
    )
