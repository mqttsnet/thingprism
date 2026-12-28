"""What the server's mails say, in the reader's language. Everything else is translated by the web app;
mail never passes through it, so its texts are here, each language written as a whole.

A letter has a plain text and an HTML body with the same content. Whatever comes from users goes into
the HTML escaped.
"""

import html
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from thingprism.core.reasons import in_language
from thingprism.core.schemas import Reason
from thingprism.modules.workspace.schemas import ROLE_LABELS, Role

CHINESE, ENGLISH = "zh-CN", "en"
SUBJECT_LENGTH = 200
BUTTON = (
    "display:inline-block;padding:10px 18px;border-radius:8px;background:#FB9678;color:#ffffff;"
    "text-decoration:none;font-weight:600"
)
MUTED = "color:#6b7280;font-size:13px"

_TEXTS: dict[str, dict[str, str]] = {
    CHINESE: {
        "hello": "{user}，你好：",
        "hello_somebody": "你好：",
        "footer": "这封邮件由 ThingPrism 发送。",
        "test_subject": "ThingPrism 测试邮件 · {workspace}",
        "test": "这是工作区「{workspace}」的测试邮件。收到它，说明 ThingPrism 可以用这个邮件服务发信了。",
        "invite_subject": "{inviter} 邀请你加入 ThingPrism 工作区「{workspace}」",
        "invite": "{inviter} 邀请你以「{role}」的身份加入 ThingPrism 工作区「{workspace}」。",
        "invite_open": "打开这个链接接受邀请：",
        "invite_button": "接受邀请",
        "invite_note": "链接 {days} 天内有效，只能使用一次。如果你不认识邀请人，忽略这封邮件即可。",
        "link_subject": "设置你的 ThingPrism 密码",
        "link": "{by} 请你设置 ThingPrism 的密码。打开下面的链接，自己选一个：",
        "link_button": "设置密码",
        "link_note": "链接 {hours} 小时内有效，只能使用一次。只有你收到了它，{by} 看不到。"
        "如果不是你要的，忽略这封邮件即可，原来的密码不会变。",
        "changed_subject": "你的 ThingPrism 登录有变化",
        "changed_password": "{by} 重置了你的 ThingPrism 密码，你在所有设备上都已退出登录。",
        "changed_two_step": "{by} 关闭了你的 ThingPrism 两步验证，你在所有设备上都已退出登录。"
        "用密码登录后可以重新开启。",
        "changed_note": "如果这不是你要的，请马上联系管理员。",
        "digest_subject": "{count} 件事需要你留意",
        "digest": "工作区「{workspace}」有 {count} 件事需要你留意：",
        "digest_more": "还有 {count} 件，打开 ThingPrism 查看。",
        "digest_settings": "不想收某类提醒，可以在「设置 → 通知」里关掉",
        "stop": "。",
        "colon": "：",
    },
    ENGLISH: {
        "hello": "Hello {user},",
        "hello_somebody": "Hello,",
        "footer": "Sent by ThingPrism.",
        "test_subject": "ThingPrism test mail · {workspace}",
        "test": "This is a test mail of the workspace “{workspace}”. It arrived, so ThingPrism can send mail"
        " through this server.",
        "invite_subject": "{inviter} invites you to the ThingPrism workspace “{workspace}”",
        "invite": "{inviter} invites you to join the ThingPrism workspace “{workspace}” as {role}.",
        "invite_open": "Open this link to accept:",
        "invite_button": "Accept the invitation",
        "invite_note": "The link works once and is valid for {days} day(s). If you do not know who sent it,"
        " ignore this mail.",
        "link_subject": "Choose your ThingPrism password",
        "link": "{by} asks you to choose a password for ThingPrism. Open this link to choose one:",
        "link_button": "Choose a password",
        "link_note": "The link works once and is valid for {hours} hour(s). Only you have received it, {by}"
        " does not see it. If you did not ask for it, ignore this mail: your password stays as it is.",
        "changed_subject": "Your ThingPrism sign-in has changed",
        "changed_password": "{by} has reset your ThingPrism password. You are signed out on every device.",
        "changed_two_step": "{by} has turned off your two-step verification in ThingPrism. You are signed out"
        " on every device. Sign in with your password to turn it on again.",
        "changed_note": "If you did not ask for this, contact an administrator at once.",
        "digest_subject": "{count} things need your attention",
        "digest": "In the workspace “{workspace}”, this needs your attention ({count}):",
        "digest_more": "{count} more: open ThingPrism to see them.",
        "digest_settings": "To stop some of these reminders, go to Settings → Notifications",
        "stop": ".",
        "colon": ": ",
    },
}
_ENGLISH_ROLES = {
    Role.OWNER: "an owner",
    Role.ADMIN: "an admin",
    Role.MEMBER: "a member",
    Role.VIEWER: "a viewer",
}
_MOMENT = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d")


@dataclass(frozen=True, slots=True)
class Letter:
    subject: str
    text: str
    html: str


@dataclass(frozen=True, slots=True)
class Event:
    """A notification that waits for its mail. A reason is missing on those of an older version."""

    title: str
    title_reason: Reason | None = None
    detail: str = ""
    detail_reason: Reason | None = None
    link: str = ""


def language_of(chosen: str) -> str:
    """A user's setting as a language of these texts. ``auto`` follows the browser, which nobody can
    ask here: Chinese, like every other text of the server."""
    return ENGLISH if chosen == ENGLISH else CHINESE


def test(language: str, *, user: str, workspace: str) -> Letter:
    say = _TEXTS[language]
    lines = [say["hello"].format(user=user), say["test"].format(workspace=workspace)]
    return Letter(
        subject=say["test_subject"].format(workspace=workspace)[:SUBJECT_LENGTH],
        text="\n\n".join(lines) + "\n",
        html=_page(say, "".join(f"<p>{_e(line)}</p>" for line in lines)),
    )


def invitation(language: str, *, inviter: str, workspace: str, role: Role, link: str, days: int) -> Letter:
    say = _TEXTS[language]
    role_name = _ENGLISH_ROLES[role] if language == ENGLISH else ROLE_LABELS[role]
    invited = say["invite"].format(inviter=inviter, role=role_name, workspace=workspace)
    note = say["invite_note"].format(days=days)
    return Letter(
        subject=say["invite_subject"].format(inviter=inviter, workspace=workspace)[:SUBJECT_LENGTH],
        text=f"{say['hello_somebody']}\n\n{invited}\n\n{say['invite_open']}\n{link}\n\n{note}\n",
        html=_page(
            say,
            f"<p>{say['hello_somebody']}</p><p>{_e(invited)}</p>"
            f'<p><a href="{_e(link)}" style="{BUTTON}">{say["invite_button"]}</a></p>'
            f'<p style="{MUTED}">{note}<br>{_e(link)}</p>',
        ),
    )


def password_link(language: str, *, user: str, by: str, link: str, hours: int) -> Letter:
    say = _TEXTS[language]
    hello, asked = say["hello"].format(user=user), say["link"].format(by=by)
    note = say["link_note"].format(hours=hours, by=by)
    return Letter(
        subject=say["link_subject"],
        text=f"{hello}\n\n{asked}\n{link}\n\n{note}\n",
        html=_page(
            say,
            f"<p>{_e(hello)}</p><p>{_e(asked)}</p>"
            f'<p><a href="{_e(link)}" style="{BUTTON}">{say["link_button"]}</a></p>'
            f'<p style="{MUTED}">{_e(note)}<br>{_e(link)}</p>',
        ),
    )


def sign_in_changed(language: str, *, user: str, by: str, what: str) -> Letter:
    """``what``: ``password`` or ``two_step``."""
    say = _TEXTS[language]
    lines = [say["hello"].format(user=user), say[f"changed_{what}"].format(by=by), say["changed_note"]]
    return Letter(
        subject=say["changed_subject"],
        text="\n\n".join(lines) + "\n",
        html=_page(say, "".join(f"<p>{_e(line)}</p>" for line in lines)),
    )


def digest(
    language: str,
    *,
    site: str,
    workspace_id: object,
    workspace: str,
    user: str,
    events: Sequence[Event],
    more: int,
) -> Letter:
    """Everything that waited for one member, in one mail. ``more``: how many are not in ``events``."""
    say = _TEXTS[language]
    total = len(events) + more
    first = sentence(events[0].title, events[0].title_reason, language)
    subject = first if total == 1 else say["digest_subject"].format(count=total)
    hello = say["hello"].format(user=user)
    opening = say["digest"].format(workspace=workspace, count=total)
    lines, items = [hello, "", opening, ""], []
    for event in events:
        title = sentence(event.title, event.title_reason, language)
        detail = sentence(event.detail, event.detail_reason, language)
        url = f"{site}{event.link}" if site and event.link else ""
        lines += [f"• {title}", *(f"  {extra}" for extra in (detail, url) if extra), ""]
        shown = f'<a href="{_e(url)}" style="color:#1f2937">{_e(title)}</a>' if url else _e(title)
        below = f'<div style="{MUTED}">{_e(detail)}</div>' if detail else ""
        items.append(f'<li style="margin:0 0 12px">{shown}{below}</li>')
    if more:
        rest = say["digest_more"].format(count=more)
        lines += [rest, ""]
        items.append(f'<li style="{MUTED}">{rest}</li>')
    settings = f"{site}/w/{workspace_id}/settings/notifications" if site else ""
    how = say["digest_settings"]
    lines.append(f"{how}{say['colon']}{settings}" if settings else f"{how}{say['stop']}")
    linked = f'<a href="{_e(settings)}" style="color:#6b7280">{how}</a>' if settings else how
    return Letter(
        subject=f"[{workspace}] {subject}"[:SUBJECT_LENGTH],
        text="\n".join(lines) + "\n",
        html=_page(
            say,
            f"<p>{_e(hello)}</p><p>{_e(opening)}</p>"
            f'<ul style="padding-left:18px">{"".join(items)}</ul>'
            f'<p style="{MUTED}">{linked}{say["stop"]}</p>',
        ),
    )


def sentence(text: str, given: Reason | None, language: str) -> str:
    """A notification's sentence. Moments in it are written out: a mail has no reader's clock."""
    if given is None:
        return text
    params = {name: _moment(value) for name, value in given.params.items()}
    return in_language(given.model_copy(update={"params": params}), language)


def _moment(value: object) -> object:
    if not isinstance(value, str) or not _MOMENT.match(value):
        return value
    try:
        return f"{datetime.fromisoformat(value).astimezone(UTC):%Y-%m-%d %H:%M} UTC"
    except ValueError:
        return value


def _e(text: str) -> str:
    return html.escape(text, quote=True)


def _page(say: dict[str, str], body: str) -> str:
    return (
        '<!doctype html><html><body style="margin:0;padding:24px;background:#f6f7f9;'
        "font-family:-apple-system,BlinkMacSystemFont,Segoe UI,PingFang SC,Microsoft YaHei,sans-serif;"
        'color:#1f2937">'
        '<div style="max-width:560px;margin:0 auto;background:#ffffff;border-radius:12px;padding:24px">'
        f"{body}"
        f'<p style="{MUTED};margin-top:24px">{say["footer"]}</p></div></body></html>'
    )
