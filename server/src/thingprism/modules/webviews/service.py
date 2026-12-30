"""Official pages of accounts (对话): opening one, knowing whether it is open, and what it shows.

A page opens in the environment of its account and nowhere else (``modules.environments``): storage of
its own, out through the account's proxy or not at all. Here is only which page belongs to which login,
who may see it, and in which state it is.

Nothing of a page comes here but whether somebody is signed in and, where the site writes it, what is
left of the quota. No cookie, no token, no word of a conversation.
"""

import contextlib
import uuid
from collections.abc import Iterable
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core import live
from thingprism.core.crypto import SecretBox
from thingprism.core.db import hold_row, utcnow
from thingprism.core.errors import Conflict, Forbidden, NotFound
from thingprism.core.live_rows import follow, follow_with
from thingprism.core.schemas import Reason
from thingprism.core.trace import event, trace
from thingprism.integrations.providers.base import PageReading, Provider, WebPage
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.service import Account
from thingprism.modules.activity import service as activity
from thingprism.modules.activity.schemas import ActivitySource, SourceEvent, SourceState
from thingprism.modules.devices import service as devices
from thingprism.modules.environments import service as environments
from thingprism.modules.environments.service import Owner
from thingprism.modules.proxies import service as proxies
from thingprism.modules.workspace.service import WorkspaceContext

from . import looking
from .exits import exits
from .models import WebView, WebViewCleared
from .reasons import reason
from .schemas import ShellRelay, ShellState, ShellView, WebViewOpen, WebViewOut

READ_QUOTA_EVERY = timedelta(minutes=15)
LOOK_EVERY_SECONDS = 5
AT_ONCE = 16
"""Pages inside the desktop app; the one shown longest ago is closed first. Its sign-in stays."""
OPEN = ("opening", "open", "cut")


# ---------------------------------------------------------------- which page, and whose


def _site(account: Account) -> tuple[Provider, WebPage]:
    found = registry.get(account.provider)
    if found is None or found.web is None:
        raise Conflict.because(reason("page_none"))
    return found, found.web


def _owner(account: Account) -> Owner:
    return Owner(
        account.workspace_id, account.identity_id, account.provider, account.proxy_id, account.owner_id
    )


def get(session: Session, ctx: WorkspaceContext, view_id: uuid.UUID) -> WebView:
    row = session.get(WebView, view_id)
    if row is None or row.workspace_id != ctx.workspace_id:
        raise NotFound("这个页面没有打开", code="page_not_open")
    _only_for(row, ctx)
    return row


def _only_for(row: WebView, ctx: WorkspaceContext) -> None:
    """The page shows somebody's conversations: nobody else opens it, whatever their role."""
    if row.opened_by is not None and row.opened_by != ctx.user.id:
        raise Forbidden.because(reason("page_private"))


def listing(session: Session, ctx: WorkspaceContext) -> list[WebViewOut]:
    """The member's own pages, open and closed: a closed one says why, and what was known of it."""
    rows = session.scalars(
        select(WebView)
        .where(WebView.workspace_id == ctx.workspace_id, WebView.opened_by == ctx.user.id)
        .order_by(WebView.shown_at.desc())
    )
    return [shown for row in rows if (shown := _shown(session, row)) is not None]


def out(session: Session, row: WebView) -> WebViewOut:
    shown = _shown(session, row)
    if shown is None:
        raise NotFound("这个页面没有打开", code="page_not_open")
    return shown


def _shown(session: Session, row: WebView) -> WebViewOut | None:
    account = session.get(Account, row.account_id)
    provider = registry.get(account.provider) if account is not None else None
    if account is None or provider is None or provider.web is None:
        return None
    device = session.get(devices.Device, row.device_id) if row.device_id is not None else None
    return WebViewOut(
        id=row.id,
        account_id=row.account_id,
        provider=provider.id,
        title=provider.descriptor.name,
        host=urlsplit(provider.web.url).hostname or "",
        engine=row.engine,  # type: ignore[arg-type]
        device_id=row.device_id,
        state=row.state,  # type: ignore[arg-type]
        reason=row.reason,
        note=environments.engine_note(session, _owner(account), device) if device is not None else None,
        zoom=row.zoom,
        signed_in=row.signed_in,
        applies=environments.applies_there(session, row.engine, row.device_id),
        shown_at=row.shown_at,
    )


# ---------------------------------------------------------------- opening and closing


def show(session: Session, ctx: WorkspaceContext, box: SecretBox, data: WebViewOpen) -> WebViewOut:
    """Open the page of this login, or bring the open one to the front."""
    account = accounts.get(session, ctx, data.account_id)
    provider, page = _site(account)
    if (why := accounts.may_use(session, ctx, account)) is not None:
        raise Forbidden.because(why)
    owner = _owner(account)
    device = environments.usable_device(session, ctx, owner, data.device_id)
    devices.hold(session, device.id)
    if hold_row(session, Account, account.id) is None:  # one page per login, however often it is asked for
        raise NotFound("这个页面没有打开", code="page_not_open")
    row = session.scalar(select(WebView).where(WebView.account_id == account.id))
    if row is not None:
        _only_for(row, ctx)
    engine = environments.engine_of(session, owner, device, native=data.native)
    if row is not None and row.state in OPEN and row.device_id == device.id and row.engine == engine:
        if engine == "browser" and row.state != "opening":
            act(session, account, row, "focus")
        row.shown_at = utcnow()
        return out(session, row)
    with trace(
        "web.open", f"打开「{account.name}」的{provider.descriptor.name}",
        params={"name": account.name, "site": provider.descriptor.name}, area="web",
        workspace_id=ctx.workspace_id, lasting=True,
        refs={"account_id": account.id, "proxy_id": account.proxy_id, "device_id": device.id},
    ):  # fmt: skip
        spec = environments.page_spec(session, box, owner, device, page.url)
        if row is None:
            row = WebView(workspace_id=ctx.workspace_id, account_id=account.id, engine=engine)
            session.add(row)
        elif row.state in OPEN:
            act(session, account, row, "close")  # it moves to another window or computer
        row.state, row.reason, row.device_id = "opening", None, device.id
        row.opened_by, row.shown_at, row.engine = ctx.user.id, utcnow(), engine
        session.flush()
        if engine == "browser":
            devices.send(
                session, device.id, "page_open", spec.model_dump(mode="json"), str(row.id), by=ctx.user.id
            )
        else:
            row.in_app = True  # the shell asks for the rest itself, see ``for_shell``
            _close_oldest(session, ctx)
    accounts.touch(session, account.id)
    return out(session, row)


def close(session: Session, ctx: WorkspaceContext, view_id: uuid.UUID) -> None:
    row = get(session, ctx, view_id)
    account = session.get(Account, row.account_id)
    if account is not None and row.state in OPEN:
        act(session, account, row, "close")


def _close_oldest(session: Session, ctx: WorkspaceContext) -> None:
    rows = session.scalars(
        select(WebView)
        .where(WebView.opened_by == ctx.user.id, WebView.engine == "embedded", WebView.state.in_(OPEN))
        .order_by(WebView.shown_at.desc())
        .offset(AT_ONCE)
    )
    for row in rows.all():
        _end(row)


def _end(row: WebView) -> None:
    """A page inside the app: without its relay it reaches nothing, and the client takes the view away."""
    exits.close(row.id)
    row.state, row.reason = "closed", None


def act(session: Session, account: Account, row: WebView, action: str, text: str = "") -> None:
    if row.engine == "embedded":
        if action == "close":
            _end(row)
        elif action == "hold":
            exits.hold(row.id, text)
        elif action == "resume":
            exits.resume(row.id)
    elif row.device_id is not None:
        payload = {"identity_id": str(account.identity_id), "action": action, "text": text}
        devices.send(session, row.device_id, "page_act", payload, str(row.id), by=row.opened_by)


@devices.on_result("page_open")
def _changed(session: Session, _device: Any, ref: str | None, result: dict[str, Any]) -> None:
    """The computer has opened the page, or its window is closed again."""
    row = session.get(WebView, uuid.UUID(ref)) if ref else None
    if row is None or row.engine != "browser":
        return
    why = result.get("reason")
    if result.get("state") == "open":
        row.state = "open" if row.state != "cut" else row.state
        return
    row.state = "closed"
    row.reason = Reason.model_validate(why) if why else None
    if result.get("ok") is False and row.reason is None:
        row.reason = reason("page_not_opened")


def set_zoom(session: Session, ctx: WorkspaceContext, view_id: uuid.UUID, percent: int) -> WebViewOut:
    row = get(session, ctx, view_id)
    row.zoom = percent
    return out(session, row)


# ---------------------------------------------------------------- what is known of the page


def confirm(session: Session, ctx: WorkspaceContext, view_id: uuid.UUID) -> WebViewOut:
    """「登录好了」: a browser of its own does not tell who is signed in, so the user says it."""
    row = get(session, ctx, view_id)
    row.signed_in = True
    session.flush()
    accounts.page_state(session, row.account_id, True)
    return out(session, row)


def read(session: Session, view_id: uuid.UUID, seen: PageReading) -> None:
    """What the page shows, where it can be looked at. The page is a stranger: the worst it can do is to
    say something wrong about its own account."""
    row = session.get(WebView, view_id)
    account = session.get(Account, row.account_id) if row is not None else None
    if row is None or account is None:
        return
    _provider, page = _site(account)
    signed_in, now = page.signed_in(seen), utcnow()
    if signed_in is not None and signed_in != row.signed_in:
        row.signed_in = signed_in
        accounts.page_state(session, account.id, signed_in)
    if page.parse_quota is None or not seen.lines or signed_in is False:
        return
    if row.quota_read_at is not None and now - row.quota_read_at < READ_QUOTA_EVERY:
        return
    reading = page.parse_quota(seen.lines, now)
    if reading is not None:
        row.quota_read_at = now
        accounts.record_quota(session, account.id, reading)


# ---------------------------------------------------------------- proxies and removed accounts


@proxies.on_change
def _proxy_changed(session: Session, workspace_id: uuid.UUID, proxy_id: uuid.UUID) -> None:
    """A proxy went down, came back or leads elsewhere: hold the pages behind it, or let them go on. The
    relay on the computer refuses by itself when the proxy is dead; it cannot know about another country."""
    rows = session.execute(
        select(WebView, Account)
        .join(Account, Account.id == WebView.account_id)
        .where(WebView.workspace_id == workspace_id, WebView.state.in_(OPEN), Account.proxy_id == proxy_id)
    ).all()
    for row, account in rows:
        why = environments.blocked_now(session, _owner(account))
        if why is not None:
            act(session, account, row, "hold", why.text)
            row.state, row.reason = "cut", why
        elif row.state == "cut":
            act(session, account, row, "resume")
            row.state, row.reason = "open", None


@accounts.on_removed
def _removed(session: Session, account: Account) -> None:
    """The login on the website goes: what its pages have stored goes too, its sign-in included."""
    found = registry.get(account.provider)
    if found is None or found.web is None:
        return
    environments.clear(session, account.identity_id)
    row = session.scalar(select(WebView).where(WebView.account_id == account.id))
    if row is not None:
        exits.close(row.id)
        if row.in_app and session.get(WebViewCleared, account.identity_id) is None:
            session.add(WebViewCleared(identity_id=account.identity_id))


# ---------------------------------------------------------------- inside the desktop app


def for_shell(session: Session, box: SecretBox, view_id: uuid.UUID) -> ShellView:
    """What the shell opens the page with. Raises ``Conflict`` when the proxy cannot be used now."""
    row = session.get(WebView, view_id)
    account = session.get(Account, row.account_id) if row is not None else None
    if row is None or account is None or row.engine != "embedded" or row.state not in OPEN:
        raise NotFound("这个页面没有打开", code="page_not_open")
    provider, page = _site(account)
    owner = _owner(account)
    device = devices.require_online(session, row.device_id) if row.device_id is not None else None
    if device is None:
        raise NotFound("这个页面没有打开", code="page_not_open")
    spec = environments.page_spec(session, box, owner, device, page.url)
    relay = exits.open(row.id, spec.proxy.endpoint()) if spec.proxy is not None else None
    return ShellView(
        id=row.id,
        title=provider.descriptor.name,
        url=page.url,
        hosts=list(page.hosts),
        sign_in_hosts=list(page.sign_in_hosts),
        data_key=account.identity_id.hex,
        relay=ShellRelay(port=relay.port, username=relay.username, password=relay.password)
        if relay
        else None,
        timezone=spec.timezone,
        locale=spec.locale,
        geolocation=spec.settings.geolocation,
        zoom=row.zoom,
        reading_script=looking.script(page.quota_near),
        reading_every_seconds=LOOK_EVERY_SECONDS,
    )


def shell_state(session: Session, view_id: uuid.UUID, data: ShellState) -> None:
    row = session.get(WebView, view_id)
    if row is None or row.engine != "embedded" or row.state == "closed":
        return
    if data.state == "open":
        row.state = "cut" if row.state == "cut" else "open"
        return
    _end(row)
    if data.state == "failed":
        row.reason = why = reason("page_not_opened")
        event("web.shell", "软件里的页面没有打开", reason=why, area="web", level="error", state="failed",
              workspace_id=row.workspace_id, refs={"account_id": row.account_id},
              detail={"shell": data.detail})  # fmt: skip


def cleared(session: Session) -> list[str]:
    return [row.identity_id.hex for row in session.scalars(select(WebViewCleared))]


def confirm_cleared(session: Session, data_key: str) -> None:
    with contextlib.suppress(ValueError):
        row = session.get(WebViewCleared, uuid.UUID(hex=data_key))
        if row is not None:
            session.delete(row)


def after_a_start(session: Session) -> None:
    """The pages inside the app ended with the server that had their relays."""
    for row in session.scalars(select(WebView).where(WebView.engine == "embedded", WebView.state.in_(OPEN))):
        row.state, row.reason = "closed", None


# ---------------------------------------------------------------- for open pages of ours


def _source(account: Account, state: SourceState, why: Reason | None = None) -> ActivitySource:
    return ActivitySource(
        id=account.id, kind="chat", name=account.name, tool=account.provider, account_id=account.id,
        pool_id=None, state=state, reason=why,
    )  # fmt: skip


@activity.provide
def _sources(session: Session, ctx: WorkspaceContext) -> Iterable[ActivitySource]:
    rows = session.execute(
        select(WebView, Account)
        .join(Account, Account.id == WebView.account_id)
        .where(
            WebView.workspace_id == ctx.workspace_id,
            WebView.opened_by == ctx.user.id,
            WebView.state.in_(("open", "cut")),
        )
    ).all()
    return [_source(account, "cut" if row.state == "cut" else "open", row.reason) for row, account in rows]


def _tell(session: Session, row: WebView) -> None:
    account = session.get(Account, row.account_id)
    if account is None or row.state == "opening":
        return
    state: SourceState = "gone" if row.state == "closed" else "cut" if row.state == "cut" else "open"
    live.tell(
        session, row.workspace_id, SourceEvent(source=_source(account, state, row.reason)),
        permission="usage.read", user_id=row.opened_by,
    )  # fmt: skip


follow(WebView, "web_views", permission="instances.use", user_id=lambda row: row.opened_by)
follow_with(WebView, _tell, quiet={"shown_at", "zoom", "signed_in", "quota_read_at"})
