"""Signing in: a small state machine on the server, the official program on a device.

``starting`` → ``waiting_browser`` | ``waiting_paste`` | ``waiting_code`` → ``checking`` → ``done``;
from anywhere to ``failed`` or ``cancelled``. An end is final: whatever a device still reports after it
is ignored.

The account exists before its sign-in does, because the device keeps the sign-in in the account's own
directory. Until the first success it is a *draft*: in no list, in no pool, and removed when the
sign-in is given up. An API key needs no device; it is tried here and is done or failed at once. Neither
does ``window``: the vendor's own page is open in a window of ours, and whoever shows it says when
somebody is signed in there (``page_state``).
"""

import uuid
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, object_session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import hold_row, utcnow
from thingprism.core.errors import AppError, BadGateway, Conflict, Forbidden, NotFound
from thingprism.core.reasons import reason, register_reasons
from thingprism.core.redact import hiding
from thingprism.core.schemas import Reason
from thingprism.core.trace import event, help_with, trace
from thingprism.integrations.llm import check_key, what_is_wrong
from thingprism.integrations.providers.base import (
    Identity,
    LoginMethod,
    Provider,
    ProviderKind,
    SignInProgress,
    SignInState,
)
from thingprism.integrations.providers.common import custom_tool, who
from thingprism.integrations.web import Outbound
from thingprism.modules.audit import service as audit
from thingprism.modules.devices import service as devices
from thingprism.modules.environments import service as environments
from thingprism.modules.proxies import service as proxies
from thingprism.modules.sharing import service as sharing
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.environments.sign_in import SignInPlace

from . import service
from .models import Account, SignIn
from .ports import models, pools
from .schemas import (
    AccountIn,
    AccountOut,
    AccountStatus,
    ExistingSignInOut,
    SignInCreate,
    SignInOut,
)

TIMEOUT = timedelta(minutes=15)
ATTENDED = timedelta(minutes=3)
"""A sign-in in the browser may hold a port others need, so it waits only while the page that started it
still asks how it goes. Not less: browsers let a page that is behind another ask once a minute, and the
person is at the vendor's page just then."""
KEEP_DRAFT = timedelta(hours=1)
"""A failed first sign-in may be tried again in another way for this long."""
OVER = frozenset({SignInState.DONE, SignInState.FAILED, SignInState.CANCELLED})
_OVER = [s.value for s in OVER]

register_reasons(
    {
        "sign_in_replaced": "已经开始了新的一次登录",
        "sign_in_other_account": "这次登录的是另一个账号，已经更新邮箱",
        "sign_in_other_workspace": "这次登录的是同一个邮箱的另一个工作区，已经换成它",
        "sign_in_already_added": "这个账号已经在列表里了",
        "sign_in_maybe_added": "「{name}」是同一个邮箱，还没读到它是哪个工作区。先刷新它的额度"
        "（登录失效就重新登录），再加这一个",
        "sign_in_workspace_untold": "已经有同一个邮箱的「{name}」，这个版本的 {tool} 说不出现在是哪个工作区。"
        "要加另一个工作区，先更新 {tool}",
        "not_in_pool": "已经登录，但没有放进选的号池：号池改动过，请到号池里再加一次",
        "page_signed_out": ("官方网页上已经退出登录了", "Signed out on the official page"),
    }
)


def start(
    session: Session,
    ctx: WorkspaceContext,
    data: SignInCreate,
    box: SecretBox,
    *,
    outbound: Outbound,
) -> SignInOut:
    found = service.provider(data.provider)
    if data.method not in found.descriptor.login_methods:
        raise Conflict("这一家不支持这种登录方式", code="sign_in_method_unsupported")
    if found.descriptor.needs_base_url and not data.base_url:
        raise AppError("请填写服务地址", code="base_url_missing")
    if data.pool_id is not None:
        pools().check(session, ctx.workspace_id, data.pool_id, found.id)
    old = service.get(session, ctx, data.account_id) if data.account_id else None
    if data.seat_id is not None:
        old = _seat(session, ctx, found, data.seat_id) or old
    else:
        _check_right(session, ctx, found, data.method, old)
    name = found.descriptor.name
    with trace(
        "sign_in.start", f"登录 {name}", params={"name": name}, workspace_id=ctx.workspace_id, lasting=True
    ) as t:
        row = _account(session, ctx, found, data, old)
        t.refer(account_id=row.id, device_id=row.device_id, proxy_id=row.proxy_id)
        _replace(session, ctx, row, data.method)
        sign_in = SignIn(
            workspace_id=ctx.workspace_id,
            account_id=row.id,
            device_id=row.device_id,
            provider=found.id,
            method=data.method.value,
            pool_id=data.pool_id,
            seat_plan_id=data.seat_id,
            state=SignInState.STARTING.value,
            trace_id=t.id,
            started_by=ctx.user.id,
            expires_at=utcnow() + (ATTENDED if _holds_a_port(row, data.method) else TIMEOUT),
        )
        session.add(sign_in)
        session.flush()
        if found.descriptor.kind == ProviderKind.API:
            t.step("key", "向服务商确认这个 Key")
            problem = _try_key(session, ctx, sign_in, row, found, data, box, outbound)
            if problem is not None:
                t.failed(problem)
                _finish(sign_in, SignInState.FAILED, problem)
        elif data.method == LoginMethod.APP or (found.sign_in is None and data.method != LoginMethod.WINDOW):
            # Isolated per-account directory where the user signs in directly inside the official client.
            _done(session, ctx, sign_in, row, None, status=AccountStatus.UNKNOWN)
        elif data.method == LoginMethod.WINDOW:
            t.step("page", "等你在官方网页上登录")
            sign_in.state = SignInState.WAITING_BROWSER.value
        else:
            t.step("device", "交给这台电脑上的官方程序")
            if row.draft:
                _ask_who_is_there(session, row)
            _send(session, sign_in, row, data, box)
    return _out(sign_in)


def _check_right(
    session: Session, ctx: WorkspaceContext, found: Provider, method: LoginMethod, old: Account | None
) -> None:
    """Whoever may use accounts may sign one in again. Everything else changes what the workspace has: a
    new account, another login of one, another API key in place of the one that is there."""
    again = old is not None and any(r.provider == found.id for r in service.logins(session, old, ctx))
    if not again or method == LoginMethod.API_KEY:
        service.require_manage(ctx)


def _seat(session: Session, ctx: WorkspaceContext, found: Provider, plan_id: uuid.UUID) -> Account | None:
    """The login this member already has with their seat. Raises unless the seat is theirs."""
    seat = sharing.seat_of(session, ctx.workspace_id, ctx.user.id, plan_id)
    if seat is None:
        raise Forbidden("这个席位没有给你", code="seat_not_yours")
    plan = sharing.seat_plan(session, ctx.workspace_id, plan_id)
    if service.vendor_of(plan.provider) != found.descriptor.vendor_id:
        raise Conflict("这个席位是另一家的", code="seat_other_vendor")
    return service.get(session, ctx, seat.account_id) if seat.account_id is not None else None


def _account(
    session: Session, ctx: WorkspaceContext, found: Provider, data: SignInCreate, old: Account | None
) -> Account:
    """The login to sign in: the one named, another one of the same account, or a new account."""
    device_id = None
    if found.descriptor.kind != ProviderKind.API and data.method != LoginMethod.WINDOW:
        wanted = data.device_id or (old.device_id if old else None) or _home_of(session, ctx, found)
        device_id = _device(session, ctx, wanted)
        if found.id.startswith(custom_tool.PREFIX) and _home_of(session, ctx, found) != device_id:
            raise Conflict("这个工具不在那台电脑上", code="tool_on_another_computer")
    if device_id is not None:
        devices.hold(session, device_id)
    row, belongs_to = None, old
    if old is not None:
        if service.vendor_of(old.provider) != found.descriptor.vendor_id:
            raise Conflict("这个账号是另一家的，不能加这种登录", code="sign_in_other_vendor")
        row = next((r for r in service.logins(session, old, ctx) if r.provider == found.id), None)
        if row is None and any(r.provider == found.id for r in service.logins(session, old)):
            # Somebody else has such a login of it, which this member knows nothing of. Theirs stands alone.
            belongs_to = None
    if data.method == LoginMethod.EXISTING:
        _only_one_uses_the_original(session, ctx, found, device_id, row)
    if row is None:
        created = service.add(
            session,
            ctx,
            found,
            method=data.method,
            name=data.name,
            color=data.color,
            proxy_id=service.chosen_proxy(session, ctx.workspace_id, data),
            device_id=device_id,
            draft=True,
            belongs_to=belongs_to,
        )
        if old is not None and not service.hold(session, old.id):
            # Removed since it was found, and with it the login. It must not come back as a new account.
            raise service.AccountNotFound("账号不存在")
        if data.options:
            created.options = service.checked_options(found, data.options)
        return created
    if not service.hold(session, row.id):  # or it would be signed in there for nobody
        raise service.AccountNotFound("账号不存在")
    if row.device_id is not None and row.device_id != device_id:
        service.note_environment([row], "env_device_changed")
    row.device_id = device_id
    row.login_method = data.method.value
    if data.options:
        row.options = service.checked_options(found, data.options)
    return row


def _home_of(session: Session, ctx: WorkspaceContext, found: Provider) -> uuid.UUID | None:
    """The computer a tool was added to. The built-in ones may be on any."""
    if not found.id.startswith(custom_tool.PREFIX):
        return None
    for device_id in devices.usable_by(session, ctx):
        if any(tool.provider_id == found.id for tool in devices.custom_tools(session, device_id)):
            return device_id
    return None


def _device(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID | None) -> uuid.UUID:
    if device_id is None:
        usual = devices.usual(session, ctx)
        if usual is None:
            raise Conflict("先选一台电脑：登录在那台电脑上进行", code="device_required")
        device_id = usual.id
    devices.require_use(session, device_id, ctx.user.id, "manage")
    devices.require_online(session, device_id)
    return device_id


def _only_one_uses_the_original(
    session: Session,
    ctx: WorkspaceContext,
    found: Provider,
    device_id: uuid.UUID | None,
    row: Account | None,
) -> None:
    """``existing`` uses the tool's own directory, which holds one sign-in: that of the person whose computer
    it is, so nobody else makes an account of it, however far the computer is opened to them."""
    if device_id is not None:
        devices.require_own(session, ctx, device_id)
    other = _of_the_original(session, ctx.workspace_id, found.id, device_id)
    if other is not None and other.owner_id not in (None, ctx.user.id):
        raise Conflict("这台电脑上现有的登录是别人在用", code="existing_of_somebody_else")
    if other is not None and other is not row:
        raise Conflict(
            f"这台电脑上现有的登录已经是「{other.name}」", code="existing_in_use", params={"name": other.name}
        )


def _of_the_original(
    session: Session, workspace_id: uuid.UUID, provider: str, device_id: uuid.UUID | None
) -> Account | None:
    """The account that works with the sign-in the computer had before."""
    return session.scalar(
        select(Account).where(
            Account.workspace_id == workspace_id,
            Account.provider == provider,
            Account.device_id == device_id,
            Account.login_method == LoginMethod.EXISTING.value,
            Account.draft.is_(False),
        )
    )


def _holds_a_port(row: Account, method: LoginMethod) -> bool:
    """The vendor's page answers to a fixed address of the computer, which one program at a time can have."""
    return method == LoginMethod.BROWSER and row.device_id is not None


def _replace(session: Session, ctx: WorkspaceContext, row: Account, method: LoginMethod) -> None:
    """One sign-in at a time per login: a new one ends the one before it. In a browser it is one per
    person, too: the official program answers on a fixed port, so theirs from before would be in the way."""
    same = SignIn.account_id == row.id
    if _holds_a_port(row, method):
        same = or_(
            same,
            and_(
                SignIn.started_by == ctx.user.id,
                SignIn.device_id == row.device_id,
                SignIn.provider == row.provider,
                SignIn.method == method.value,
            ),
        )
    for before in session.scalars(select(SignIn).where(same, SignIn.state.not_in(_OVER))):
        _tell_cancel(session, before)
        _finish(before, SignInState.CANCELLED, reason("sign_in_replaced"))


def _send(session: Session, sign_in: SignIn, row: Account, data: SignInCreate, box: SecretBox) -> None:
    if row.device_id is None:  # pragma: no cover - _device has chosen one
        raise Conflict("先选一台电脑：登录在那台电脑上进行", code="device_required")
    if data.method == LoginMethod.API_KEY:
        key = (data.api_key or "").strip()
        if not key:
            raise AppError("还没有填 API Key", code="api_key_missing")
        service.keep_key(box, row, key)
        row.base_url = service.address(data.base_url)
    payload = {
        **service.tool_spec(session, box, row.id).model_dump(mode="json"),
        "sign_in_id": str(sign_in.id),
        "method": sign_in.method,
    }
    if data.method == LoginMethod.BROWSER:
        payload["place"] = _place(session, row, data, box).model_dump(mode="json")
    devices.send(session, row.device_id, "sign_in", payload, str(sign_in.id), by=sign_in.started_by)


def _place(session: Session, row: Account, data: SignInCreate, box: SecretBox) -> SignInPlace:
    """Where the official page opens. The account's own window needs a way out that may be used now."""
    if data.place != "builtin" or row.device_id is None:
        return SignInPlace(browser=data.browser or "default")
    owner = environments.Owner(row.workspace_id, row.identity_id, row.provider, row.proxy_id, row.owner_id)
    device = devices.require_online(session, row.device_id)
    return SignInPlace(page=environments.page_spec(session, box, owner, device))


# ---------------------------------------------------------------- API keys


def _try_key(
    session: Session,
    ctx: WorkspaceContext,
    sign_in: SignIn,
    row: Account,
    found: Provider,
    data: SignInCreate,
    box: SecretBox,
    outbound: Outbound,
) -> Reason | None:
    """Ask the service whether it takes the key, and only then keep it."""
    key = (data.api_key or "").strip()
    base_url = service.address(data.base_url)
    sign_in.state = SignInState.CHECKING.value
    problem, listed = _key_problem(session, row, found, base_url, key, box, outbound)
    if problem is not None and (listed or not data.models):
        return problem
    row.base_url = base_url
    service.keep_key(box, row, key)
    if data.models:
        models().type_in(session, row, data.models)
    _done(session, ctx, sign_in, row, None)
    if not listed and sign_in.message is None:
        sign_in.message = problem or (reason("try_no_list") if not data.models else None)
    return None


def _key_problem(
    session: Session,
    row: Account,
    found: Provider,
    base_url: str | None,
    key: str,
    box: SecretBox,
    outbound: Outbound,
) -> tuple[Reason | None, bool]:
    """What is wrong with the key, and whether the service has given a list of its models."""
    if found.gateway is None:
        return None, True
    proxy = proxies.endpoint(session, box, row.proxy_id) if row.proxy_id is not None else None
    with hiding(key):
        failure = check_key(
            found.gateway,
            base_url,
            key,
            proxy,
            options=row.options,
            addresses=outbound.addresses,
            transport=outbound.transport,
        )
    if failure is None:
        return None, True
    if failure.no_list and not failure.page:
        return None, False
    return what_is_wrong(failure, own_address=base_url is not None)[0], not failure.no_list


def add_key(
    session: Session, ctx: WorkspaceContext, data: AccountIn, box: SecretBox, *, outbound: Outbound
) -> AccountOut:
    """``POST /accounts``: an API key account in one step. A key that does not work is not kept."""
    out = start(
        session,
        ctx,
        SignInCreate(
            provider=data.provider,
            method=LoginMethod.API_KEY,
            name=data.name,
            color=data.color,
            proxy_id=service.chosen_proxy(session, ctx.workspace_id, data),
            pool_id=data.pool_id,
            api_key=data.api_key,
            base_url=data.base_url,
            options=data.options,
            models=data.models,
        ),
        box,
        outbound=outbound,
    )
    row = service.get(session, ctx, out.account_id)
    if out.state != SignInState.DONE:
        service.remove(session, row)
        error = BadGateway.because(out.message or reason("needs_login"))
        error.trace_id = out.trace_id
        raise error
    row.tags, row.note = list(data.tags), data.note
    return service.account_out(session, ctx, row)


def recheck_key(session: Session, row: Account, box: SecretBox, *, outbound: Outbound) -> None:
    """See whether a stored key still works (刷新)."""
    found = service.provider(row.provider)
    key = service.secret(session, box, row.id)
    problem, listed = _key_problem(session, row, found, row.base_url, key, box, outbound)
    if problem is None or (not listed and models().known(session, row.id).typed):
        service.set_status(session, row, AccountStatus.OK)
    elif problem.code in ("try_key_refused", "try_place_refused"):
        service.set_status(session, row, AccountStatus.NEEDS_LOGIN, problem)
    else:
        raise BadGateway.because(problem)


# ---------------------------------------------------------------- while it is going on


def get(session: Session, ctx: WorkspaceContext, sign_in_id: uuid.UUID) -> SignIn:
    row = session.get(SignIn, sign_in_id)
    if row is None or row.workspace_id != ctx.workspace_id or row.started_by not in (None, ctx.user.id):
        raise NotFound("这次登录不存在", code="sign_in_gone")
    return row


def read(session: Session, ctx: WorkspaceContext, sign_in_id: uuid.UUID) -> SignInOut:
    """How it goes. Asking also keeps it alive (``ATTENDED``), up to the end nobody can move."""
    row = get(session, ctx, sign_in_id)
    if row.state not in _OVER:
        kept = min(utcnow() + ATTENDED, row.created_at + TIMEOUT)
        if kept - row.expires_at > ATTENDED / 6:  # not a write for every question
            row.expires_at = kept
    return _out(row)


def paste(session: Session, ctx: WorkspaceContext, sign_in_id: uuid.UUID, text: str) -> SignInOut:
    """Hand what the user pasted to the waiting program. A wrong paste comes back as
    ``waiting_paste`` with a message."""
    row = get(session, ctx, sign_in_id)
    if row.state in _OVER or row.device_id is None:
        raise Conflict.because(reason("sign_in_not_waiting"))
    devices.require_use(session, row.device_id, ctx.user.id, "manage")
    payload = {"sign_in_id": str(row.id), "text": text}
    devices.send(session, row.device_id, "sign_in_paste", payload, str(row.id), by=ctx.user.id)
    row.state, row.message = SignInState.CHECKING.value, None
    session.flush()
    return _out(row)


def cancel(session: Session, ctx: WorkspaceContext, sign_in_id: uuid.UUID) -> None:
    """Give up, or close the dialog after a failure. An account that never worked goes with it."""
    row = get(session, ctx, sign_in_id)
    if row.state not in _OVER:
        _tell_cancel(session, row)
        _finish(row, SignInState.CANCELLED, reason("sign_in_cancelled"))
    account = session.get(Account, row.account_id)
    if account is not None and account.draft:
        service.remove(session, account)


def _tell_cancel(session: Session, row: SignIn) -> None:
    if row.device_id is not None:
        devices.send(session, row.device_id, "sign_in_cancel", {"sign_in_id": str(row.id)}, str(row.id))


@devices.on_result("sign_in")
def progress(session: Session, _device: Any, ref: str | None, result: dict[str, Any]) -> None:
    """What the device reports, several times per sign-in. Late and repeated reports change nothing."""
    row = session.get(SignIn, uuid.UUID(ref)) if ref else None
    account = session.get(Account, row.account_id) if row is not None else None
    if row is None or account is None or row.state in _OVER:
        return
    now = SignInProgress.model_validate(result)
    row.url = now.url or row.url
    row.user_code = now.user_code or row.user_code
    row.message = now.reason
    row.expires_at = now.expires_at or row.expires_at
    if now.state == SignInState.DONE:
        ctx = workspace.member_context(session, row.workspace_id, row.started_by)
        _done(session, ctx, row, account, now.identity)
    elif now.state in OVER:
        _finish(row, now.state, now.reason)
    elif now.state.value != row.state:
        row.state = now.state.value
        event(
            "sign_in.start",
            _WAITING.get(now.state, "登录进行中"),
            step=now.state.value,
            state="started",
            workspace_id=row.workspace_id,
            trace_id=row.trace_id,
            refs={"account_id": row.account_id, "device_id": row.device_id},
        )


@devices.on_result("sign_in_paste")
def pasted(session: Session, _device: Any, ref: str | None, result: dict[str, Any]) -> None:
    """Whether the computer could do something with what was pasted. If not, the user is told why and may
    paste again; a paste that was right is followed by the sign-in's own reports."""
    row = session.get(SignIn, uuid.UUID(ref)) if ref else None
    if row is None or row.state in _OVER or result.get("ok"):
        return
    why = Reason.model_validate(result["reason"]) if result.get("reason") else reason("sign_in_not_waiting")
    if why.code == "sign_in_not_waiting":
        # The program that waited for it has ended, so nobody would take another try either.
        _finish(row, SignInState.FAILED, why)
    else:
        row.state, row.message = SignInState.WAITING_PASTE.value, why


def signed_in_since(session: Session, account_id: uuid.UUID, moment: datetime) -> bool:
    """Whether a sign-in has worked since. What was asked before that may be about somebody else."""
    found = select(SignIn.id).where(
        SignIn.account_id == account_id, SignIn.state == SignInState.DONE.value, SignIn.ended_at > moment
    )
    return session.scalar(found.limit(1)) is not None


def page_state(session: Session, account_id: uuid.UUID, signed_in: bool, plan: str | None = None) -> None:
    """The official page of a chat login shows that somebody is, or that nobody is, signed in there."""
    account = session.get(Account, account_id)
    if account is None:
        return
    waiting = session.scalar(
        select(SignIn).where(
            SignIn.account_id == account_id,
            SignIn.method == LoginMethod.WINDOW.value,
            SignIn.state.not_in(_OVER),
        )
    )
    if signed_in and waiting is not None:
        ctx = workspace.member_context(session, waiting.workspace_id, waiting.started_by)
        _done(session, ctx, waiting, account, Identity(plan=plan))
    elif account.draft:
        return  # nobody has signed in yet, or the sign-in was over before somebody did
    elif signed_in:
        account.plan = plan or account.plan
        service.set_status(session, account, AccountStatus.OK)
    elif account.status == AccountStatus.OK:
        service.set_status(session, account, AccountStatus.NEEDS_LOGIN, reason("page_signed_out"))


_WAITING = {
    SignInState.WAITING_BROWSER: "等你在官方登录页上登录",
    SignInState.WAITING_PASTE: "等你把登录后的内容贴回来",
    SignInState.WAITING_CODE: "等你在官网输入设备码",
    SignInState.CHECKING: "正在确认登录",
}


# ---------------------------------------------------------------- how it ends


def _done(
    session: Session,
    ctx: WorkspaceContext | None,
    sign_in: SignIn,
    row: Account,
    identity: Identity | None,
    *,
    status: AccountStatus = AccountStatus.OK,
) -> None:
    message: Reason | None = None
    first = row.draft
    if first and row.device_id is not None:
        # One after the other: of two that end at the same moment, both would find that nobody has it.
        hold_row(session, devices.Device, row.device_id)
        if sign_in.method == LoginMethod.EXISTING.value and _of_the_original(
            session, row.workspace_id, row.provider, row.device_id
        ):
            _finish(sign_in, SignInState.FAILED, reason("sign_in_already_added"))
            return
    if identity is not None:
        if first and (other := _same_person(session, row, identity)) is not None:
            _finish(sign_in, SignInState.FAILED, _why_not_twice(session, other, identity))
            return
        if who.elsewhere(row.identity_key, identity.key):
            message = reason("sign_in_other_workspace")
        elif row.identity_key and identity.key and not who.same(row.identity_key, identity.key):
            message = reason("sign_in_other_account")
        if identity.key:
            kept = who.same(row.identity_key, identity.key)
            row.vendor_workspace = identity.workspace or (row.vendor_workspace if kept else None)
        row.identity_key = who.fuller(identity.key, row.identity_key)
        row.identity_hint = identity.hint or row.identity_hint
        row.email = identity.email or row.email
        row.plan = identity.plan or row.plan
    if row.kind != ProviderKind.API and row.owner_id is None:
        row.owner_id = sign_in.started_by  # from before accounts had owners
    service.set_status(session, row, status)
    if first:
        message = service.joined(session, ctx, row, pool_id=sign_in.pool_id)
    if sign_in.seat_plan_id is not None and sign_in.started_by is not None:
        # Taken back meanwhile: then there is no seat any more, and the login goes with the next look.
        seat = sharing.seat_of(session, row.workspace_id, sign_in.started_by, sign_in.seat_plan_id)
        if seat is not None:
            seat.account_id = seat.account_id or row.id
    audit.record(
        session,
        ctx,
        "account.created" if first else "account.signed_in",
        workspace_id=row.workspace_id,
        target_type="account",
        target_id=row.id,
        target_label=row.name,
        account_id=row.id,
        proxy_id=row.proxy_id,
        details={"provider": row.provider, "method": sign_in.method},
        private_to=row.owner_id,
    )
    _finish(sign_in, SignInState.DONE, message)


def _same_person(session: Session, row: Account, identity: Identity) -> Account | None:
    """The same account of the vendor, signed in on the same computer under another entry."""
    if not identity.key:
        return None
    others = session.scalars(
        select(Account).where(
            Account.workspace_id == row.workspace_id,
            Account.provider == row.provider,
            Account.identity_key.is_not(None),
            Account.owner_id.is_not_distinct_from(row.owner_id),
            Account.device_id == row.device_id,
            Account.id != row.id,
            Account.draft.is_(False),
        )
    ).all()
    crowded = who.crowded([identity.key, *(o.identity_key for o in others)])
    return next((o for o in others if who.same(o.identity_key, identity.key, crowded)), None)


def _why_not_twice(session: Session, other: Account, identity: Identity) -> Reason:
    """The same account, or one of the same person where one of the two does not say its workspace. That is
    not claimed to be the same."""
    if other.identity_key == identity.key:
        return reason("sign_in_already_added")
    if who.parts(other.identity_key)[1]:
        tool = service.provider(other.provider).descriptor.name
        return reason("sign_in_workspace_untold", name=other.name, tool=tool)
    service.read_soon(session, other.id)
    return reason("sign_in_maybe_added", name=other.name)


def _ask_who_is_there(session: Session, row: Account) -> None:
    """Somebody is about to add another one. Those here that came before their tool told the workspace are
    read meanwhile, so that it is known by then which of them is the same."""
    there = select(Account).where(
        Account.workspace_id == row.workspace_id,
        Account.provider == row.provider,
        Account.device_id == row.device_id,
        Account.identity_key.is_not(None),
        Account.draft.is_(False),
    )
    for other in session.scalars(there).all():
        if not who.parts(other.identity_key)[1]:
            service.read_soon(session, other.id)


def _finish(row: SignIn, state: SignInState, message: Reason | None) -> None:
    row.state, row.message, row.ended_at = state.value, message, utcnow()
    row.url = row.user_code = None  # of no use to anyone any more
    session = object_session(row)
    account = session.get(Account, row.account_id) if session is not None else None
    name = account.name if account is not None else ""
    more: dict[str, Any] = {
        "reason": message,
        "workspace_id": row.workspace_id,
        "trace_id": row.trace_id,
        "refs": {"account_id": row.account_id, "device_id": row.device_id},
    }
    if state == SignInState.DONE:
        event("sign_in.done", f"「{name}」登录成功", params={"name": name}, state="ok", **more)
    elif state == SignInState.CANCELLED:
        event("sign_in.given_up", f"「{name}」的登录取消了", params={"name": name}, state="ok", **more)
    else:
        event(
            "sign_in.failed",
            f"「{name}」没有登录成功",
            params={"name": name},
            level="error",
            state="failed",
            **more,
        )


def sweep(session: Session, now: datetime) -> None:
    """End sign-ins nobody finished, and remove accounts that never worked."""
    late = select(SignIn).where(SignIn.state.not_in(_OVER), SignIn.expires_at < now)
    for row in session.scalars(late).all():
        _tell_cancel(session, row)
        _finish(row, SignInState.FAILED, reason("sign_in_timeout"))
    session.flush()
    active = select(SignIn.account_id).where(SignIn.state.not_in(_OVER))
    old = select(Account).where(
        Account.draft.is_(True), Account.created_at < now - KEEP_DRAFT, Account.id.not_in(active)
    )
    for account in session.scalars(old).all():
        service.remove(session, account)


def existing(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID | None) -> list[ExistingSignInOut]:
    """Sign-ins that are already on this member's own computers, and the accounts that use them. Whoever may
    only use a computer is not told who its person is at the vendors."""
    used = select(Account).where(
        Account.workspace_id == ctx.workspace_id,
        Account.login_method == LoginMethod.EXISTING.value,
        Account.draft.is_(False),
    )
    known = {(r.provider, r.device_id): r.identity_id for r in session.scalars(used)}
    mine = devices.owned_by(session, ctx)
    return [
        ExistingSignInOut(
            device_id=s.device_id,
            provider=s.provider,
            email=s.email,
            identity_hint=s.identity_hint,
            plan=s.plan,
            account_id=known.get((s.provider, s.device_id)),
        )
        for s in devices.existing_sign_ins(session, ctx.workspace_id, device_id)
        if s.device_id in mine
    ]


def _out(row: SignIn) -> SignInOut:
    return SignInOut(
        id=row.id,
        provider=row.provider,
        method=LoginMethod(row.method),
        state=row.state,  # type: ignore[arg-type]
        url=row.url,
        user_code=row.user_code,
        message=row.message,
        help=help_with(row.message) if row.state in (SignInState.FAILED, SignInState.DONE) else None,
        account_id=row.account_id,
        expires_at=row.created_at + TIMEOUT,
        trace_id=row.trace_id,
    )
