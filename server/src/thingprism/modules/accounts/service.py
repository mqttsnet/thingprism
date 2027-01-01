"""The list of accounts: reading it, adding API keys, changing and removing accounts.

To the user an account is one person at one vendor. Here it is one row per *login* (the vendor's tool,
its website, a key), because each has its own sign-in, quota and pool; ``identity_id`` holds them
together. What belongs to the person (name, tags, note, proxy, region, one-time code) is written to all
of the rows at once, so no code that has one login in hand needs to look for the others.

Other modules come in here: ``get``, ``usable``, ``secret``, ``record_quota``, ``states`` and what
happened to an account (``failed``, ``succeeded``, ``touch``, ``set_status``).
"""

import uuid
from collections.abc import Callable, Collection, Iterable, Sequence
from datetime import datetime, timedelta
from typing import Any, Protocol
from urllib.parse import urlsplit

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox, SecretUnreadable, key_hint
from thingprism.core.db import get_or_add, hold_row, utcnow
from thingprism.core.errors import AppError, Conflict, Forbidden, NotFound
from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason
from thingprism.core.trace import register_hints
from thingprism.integrations.llm import InvalidBaseURL, normalize_base_url
from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
from thingprism.integrations.providers.base import (
    LoginMethod,
    Provider,
    ProviderKind,
    QuotaReading,
    ShareGroup,
    Use,
)
from thingprism.integrations.providers.common import who
from thingprism.integrations.providers.registry import registry
from thingprism.modules.audit import service as audit
from thingprism.modules.devices import service as devices
from thingprism.modules.environments import service as environments
from thingprism.modules.notifications import service as notifications
from thingprism.modules.notifications.schemas import Category
from thingprism.modules.proxies import service as proxies
from thingprism.modules.sharing import service as sharing
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import AccountSpec, ProxySpec, ToolSpec

from . import cards as cards  # how a notice shows one
from . import expiring, quota, resetting
from . import watching as watching  # what open pages hear is said there
from .arriving import (
    Brought,
    arrived,
    describe,
    drop_otp,
    keep_otp,
    left,
    otp_secret,
    set_aside,
    sign_in_with_key,
    signed_in_again,
)
from .cooldown import ErrorKind
from .models import Account, AccountSettings, QuotaState, ResetUse
from .ports import Pools, connect_models, connect_pools, models, pools
from .schemas import (
    AccountLoginOut,
    AccountModels,
    AccountOut,
    AccountSettingsIO,
    AccountStatus,
    AccountUpdate,
    QuotaOut,
    Share,
)
from .state import (
    BALANCE_EVERY,
    AccountState,
    cool_down,
    failed,
    in_use,
    pace,
    proxy_problems,
    resting_models,
    set_status,
    settings_of,
    states,
    status,
    succeeded,
    touch,
)
from .state import (
    wake as wake_cooldown,
)

__all__ = [
    "Account",
    "AccountState",
    "Brought",
    "ErrorKind",
    "Pools",
    "arrived",
    "connect_models",
    "connect_pools",
    "cool_down",
    "describe",
    "drop_otp",
    "failed",
    "get",
    "in_use",
    "keep_otp",
    "left",
    "otp_secret",
    "read_soon",
    "record_quota",
    "resting_models",
    "secret",
    "set_aside",
    "set_status",
    "sign_in_with_key",
    "signed_in_again",
    "states",
    "succeeded",
    "tool_spec",
    "touch",
    "usable",
]

COLOR_SLOTS = tuple("12345678")
"""The palette of the page (``--s1`` to ``--s8``)."""
OF_THE_TEAM = frozenset({"name", "plan", "expires_on"})
"""Fields of a seat that its holder does not change."""
SHARED = ("name", "color", "tags", "note", "proxy_id", "cli_timezone", "otp_sealed")
"""Columns that belong to the whole account and are the same in all of its rows."""
NOTE_FOR = timedelta(days=7)
"""How long a change of what the vendor sees is pointed out."""
LOW_AGAIN = timedelta(hours=12)
SIGNED_OUT = frozenset({"sign_in_needed", "sign_in_not_found", "api_key_refused", "other_workspace"})
"""Reasons of a failed reading that mean the sign-in is gone, or another one, not that reading went wrong."""

register_reasons(
    {
        "other_workspace": "这个邮箱现在登录的是另一个工作区，额度是分开的。重新登录时选原来的那个",
        "env_exit_changed": "{date} 换过出口",
        "env_proxy_changed": "{date} 换过代理",
        "env_region_changed": "{date} 改过时区或语言",
        "env_device_changed": "{date} 换过电脑",
        "provider_missing": "这个版本里没有它的支持",
        "base_url_invalid": (
            "请填写完整的服务地址，例如 https://api.example.com/v1；只有本机和局域网可以用 http",
            "Enter the whole address, such as https://api.example.com/v1."
            " Only this computer and the local network may use http",
        ),
        "base_url_needs_key": "换到另一个地址，要把 API Key 再填一次：Key 只发给填它时的那个地址",
        "account_not_shared": "这个账号没有共享给你",
    }
)
register_hints(
    {
        "account_not_found": ("刷新一下列表", None),
        "account_limit": ("请管理员提高这个工作区的账号上限", None),
        "api_key_missing": ("粘贴 API Key 再保存", "relogin"),
        "key_unreadable": ("重新填写这个 API Key", "relogin"),
    }
)


class AccountNotFound(NotFound):
    code = "account_not_found"


class ProviderUnknown(NotFound):
    code = "provider_not_found"


def seal_context(account_id: uuid.UUID) -> str:
    return f"account:{account_id}"


def provider(provider_id: str) -> Provider:
    found = registry.get(provider_id)
    if found is None:
        raise ProviderUnknown("这个版本里没有这一家的支持", details={"provider": provider_id})
    return found


def use_of(row: Account) -> Use:
    """What the login is for. Falls back to its kind when the provider is missing from this build."""
    found = registry.get(row.provider)
    if found is not None:
        return found.descriptor.use
    return {"tool": Use.WORK, "api": Use.GATEWAY, "web": Use.CHAT}.get(row.kind, Use.WORK)


def vendor_of(provider_id: str) -> str:
    found = registry.get(provider_id)
    return found.descriptor.vendor_id if found else provider_id


# ---------------------------------------------------------------- reading


Asker = WorkspaceContext | uuid.UUID
"""Who asks: a member, who is told nothing about logins that belong to somebody else, or the server
itself for a whole workspace. Whatever ends up in an answer to a person is asked for with their context."""


def _workspace(asker: Asker) -> uuid.UUID:
    return asker if isinstance(asker, uuid.UUID) else asker.workspace_id


def _may_see(asker: Asker, row: Account) -> bool:
    return isinstance(asker, uuid.UUID) or row.owner_id in (None, asker.user.id)


def get(session: Session, asker: Asker, account_id: uuid.UUID) -> Account:
    """One login. Drafts too: a sign-in that has not finished needs its account. One that belongs to
    somebody else is not there."""
    row = session.get(Account, account_id)
    if row is None or row.workspace_id != _workspace(asker) or not _may_see(asker, row):
        raise AccountNotFound("账号不存在")
    return row


def logins(session: Session, row: Account, asker: Asker | None = None) -> list[Account]:
    """All logins of the same account, the first one first; with ``asker``, those they may know of."""
    rows = session.scalars(
        select(Account)
        .where(Account.workspace_id == row.workspace_id, Account.identity_id == row.identity_id)
        .order_by(Account.created_at, Account.id)
    )
    return [r for r in rows if asker is None or _may_see(asker, r)]


def of_identity(session: Session, workspace_id: uuid.UUID, identity_id: uuid.UUID) -> list[Account]:
    """The logins of an account, whoever may see them, the first one first."""
    rows = select(Account).where(Account.workspace_id == workspace_id, Account.identity_id == identity_id)
    return list(session.scalars(rows.order_by(Account.created_at, Account.id)))


def statuses(session: Session, workspace_id: uuid.UUID) -> dict[str, dict[str, int]]:
    """Provider -> status -> how many, for the diagnostics package."""
    counts: dict[str, dict[str, int]] = {}
    for row in _all(session, workspace_id):
        found = counts.setdefault(row.provider, {})
        found[row.status] = found.get(row.status, 0) + 1
    return counts


def _all(session: Session, asker: Asker) -> list[Account]:
    rows = session.scalars(
        select(Account)
        .where(Account.workspace_id == _workspace(asker), Account.draft.is_(False))
        .order_by(Account.created_at, Account.id)
    )
    return [r for r in rows if _may_see(asker, r)]


def every_login(session: Session, ctx: WorkspaceContext) -> list[Account]:
    """All logins this member may learn of: their own and the workspace's API keys. These are also the ones
    they may take along to another computer."""
    return _all(session, ctx)


def rows_of(session: Session, asker: Asker, ids: Collection[uuid.UUID]) -> list[Account]:
    """The logins with these IDs that are in the workspace and signed in at least once."""
    wanted = set(ids)
    return [r for r in _all(session, asker) if r.id in wanted]


def api_accounts(session: Session, workspace_id: uuid.UUID) -> list[Account]:
    """Every API key account the gateway may use; ``usable`` says whether it can right now."""
    return [
        r
        for r in _all(session, workspace_id)
        if r.kind == ProviderKind.API and not r.paused and not _personal_only(r.provider)
    ]


def _personal_only(provider_id: str) -> bool:
    found = registry.get(provider_id)
    return found is not None and found.descriptor.personal_only


def list_accounts(session: Session, ctx: WorkspaceContext, *, use: Use | None = None) -> list[AccountOut]:
    out = _outs(session, ctx, _all(session, ctx))
    return [a for a in out if use is None or any(login.use == use for login in a.logins)]


def account_out(session: Session, ctx: WorkspaceContext, row: Account) -> AccountOut:
    """The whole account a login belongs to, as far as this member may see it."""
    shown = [r for r in logins(session, row, ctx) if not r.draft or r is row]
    return _outs(session, ctx, shown)[0]


def names(session: Session, asker: Asker) -> dict[uuid.UUID, tuple[str, str]]:
    """Login -> (name, provider), for pages that only name accounts."""
    return {r.id: (r.name, r.provider) for r in _all(session, asker)}


def remaining(session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, int | None]:
    """Login -> percent left of its tightest limit; ``None``: not known."""
    ids = [r.id for r in _all(session, workspace_id)]
    known = quota.known(session, ids)
    return {i: known[i].tightest() if i in known else None for i in ids}


def of_workspace(session: Session, workspace_id: uuid.UUID) -> list[Account]:
    """The logins that belong to nobody in particular: the API keys everybody works with."""
    return [r for r in _all(session, workspace_id) if r.owner_id is None]


def private_counts(session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, int]:
    """Member -> how many accounts of their own they use here. A team may know that there are some, and
    nothing else about them."""
    rows = session.execute(
        select(Account.owner_id, func.count(func.distinct(Account.identity_id)))
        .where(Account.workspace_id == workspace_id, Account.owner_id.is_not(None), Account.draft.is_(False))
        .group_by(Account.owner_id)
    )
    return {owner_id: count for owner_id, count in rows if owner_id is not None}


def hidden_from(session: Session, ctx: WorkspaceContext) -> set[uuid.UUID]:
    """Logins of other members, for lists that are not made of accounts but mention them."""
    return {r.id for r in _all(session, ctx.workspace_id) if not _may_see(ctx, r)}


def account_counts(session: Session, workspace_ids: Collection[uuid.UUID]) -> dict[uuid.UUID, int]:
    if not workspace_ids:
        return {}
    rows = session.execute(
        select(Account.workspace_id, func.count(func.distinct(Account.identity_id)))
        .where(Account.workspace_id.in_(set(workspace_ids)), Account.draft.is_(False))
        .group_by(Account.workspace_id)
    )
    return {workspace_id: count for workspace_id, count in rows}


def _outs(session: Session, ctx: WorkspaceContext, rows: Sequence[Account]) -> list[AccountOut]:
    now, workspace_id = utcnow(), ctx.workspace_id
    pays = "accounts.manage" in workspace.permissions_of(ctx)
    known = states(session, rows, now)
    tired = resting_models(session, known, now)
    pool_of = pools().pool_of(session, workspace_id)
    minutes = settings_of(session, workspace_id).quota_refresh_minutes
    chosen = environments.settings_in(session, workspace_id)
    uses = {
        u.account_id: u
        for u in session.scalars(select(ResetUse).where(ResetUse.workspace_id == workspace_id))
    }
    grouped: dict[uuid.UUID, list[Account]] = {}
    for row in rows:
        grouped.setdefault(row.identity_id, []).append(row)

    def reading(row: Account) -> QuotaOut | None:
        if row.kind == ProviderKind.API and row.owner_id is None and not pays:
            return None  # what the team has left at a service is for who looks after its keys
        return known[row.id].quota.out(now, pace(row, minutes))

    out: list[AccountOut] = []
    for group in grouped.values():
        first = group[0]
        state, why = status(first)
        rest = known[first.id]
        environment = chosen.get(first.identity_id) or environments.EnvironmentSettings()
        out.append(
            AccountOut(
                id=first.id,
                vendor_id=vendor_of(first.provider),
                logins=[_login(r, reading(r), pool_of.get(r.id)) for r in group],
                provider=first.provider,
                kind=ProviderKind(first.kind),
                use=use_of(first),
                login_method=LoginMethod(first.login_method),
                name=first.name,
                color=first.color,
                email=first.email,
                plan=first.plan,
                expires_on=first.expires_on,
                tags=list(first.tags),
                note=first.note,
                status=state,
                status_reason=why,
                is_default=first.is_default,
                pool_id=pool_of.get(first.id),
                proxy_id=first.proxy_id,
                device_id=first.device_id,
                timezone=environment.timezone,
                locale=environment.locale,
                cli_timezone=first.cli_timezone,
                share=Share(skills=first.share_skills, mcp=first.share_mcp, history=first.share_history),
                options=dict(first.options),
                quota=reading(first),
                reset_use=resetting.shown(uses.get(first.id), now),
                cooldown_until=rest.resting_until,
                cooldown_reason=rest.resting_reason,
                resting_models=tired.get(first.id, []),
                key_hint=first.key_hint,
                base_url=first.base_url,
                balance_alert=first.balance_alert if pays else None,
                has_otp=first.otp_sealed is not None,
                identity_hint=first.identity_hint,
                vendor_workspace=first.vendor_workspace,
                environment_note=_environment(first, now),
                last_used_at=max((r.last_used_at for r in group if r.last_used_at), default=None),
                created_at=first.created_at,
            )
        )
    return out


def _login(row: Account, reading: QuotaOut | None, pool_id: uuid.UUID | None) -> AccountLoginOut:
    state, why = status(row)
    return AccountLoginOut(
        account_id=row.id,
        provider=row.provider,
        use=use_of(row),
        email=row.email,
        plan=row.plan,
        status=state,
        status_reason=why,
        quota=reading,
        pool_id=pool_id,
        is_default=row.is_default,
    )


def _environment(row: Account, now: datetime) -> Reason | None:
    changed = row.environment_changed_at
    return row.environment_note if changed is not None and now - changed < NOTE_FOR else None


# ---------------------------------------------------------------- what others ask


def usable(session: Session, workspace_id: uuid.UUID, account_id: uuid.UUID) -> Reason | None:
    """Why the account cannot be used now; ``None``: it can."""
    row = get(session, workspace_id, account_id)
    now = utcnow()
    return states(session, [row], now)[row.id].why_not(now)


def wake(
    session: Session, ctx: WorkspaceContext, account_id: uuid.UUID, *, model: str | None = None
) -> AccountOut:
    """Clear active cooldowns on an account (or a single resting model) so it can be tried right away."""
    row = get(session, ctx, account_id)
    require_change(ctx, row)
    for login in logins(session, row):
        wake_cooldown(session, login.id, model=model)
    return account_out(session, ctx, row)


def may_use(session: Session, ctx: WorkspaceContext, row: Account) -> Reason | None:
    """Why this member may not use the account; ``None``: they may. A person's login is theirs alone:
    vendors sell a subscription to one person, and sharing it is what gets accounts closed. The
    workspace's API keys are for admins, and for members through a pool that was shared with them."""
    if row.owner_id is not None:
        return None if row.owner_id == ctx.user.id else reason("account_private")
    if row.device_id is not None and row.device_id not in devices.usable_by(session, ctx):
        return reason("account_private")
    admin = "accounts.manage" in workspace.permissions_of(ctx)
    if row.kind == ProviderKind.API and not admin and row.id not in pools().shared_with(session, ctx):
        return reason("account_not_shared")
    return None


def secret(session: Session, box: SecretBox, account_id: uuid.UUID) -> str:
    """The API key in the clear: for a request of the gateway or the start of a tool, never to show."""
    row = session.get(Account, account_id)
    if row is None:
        raise AccountNotFound("账号不存在")
    if row.secret_sealed is None:
        return ""
    try:
        return box.open(row.secret_sealed, context=seal_context(row.id))
    except SecretUnreadable:
        raise Conflict(
            "保存的 API Key 打不开（服务密钥可能换过），请重新填写", code="key_unreadable"
        ) from None


def region(session: Session, row: Account) -> tuple[str | None, str | None]:
    """Time zone and language of the account's own windows; ``None``: as the computer."""
    return environments.region(session, row.identity_id, row.proxy_id)


def tool_spec(session: Session, box: SecretBox, account_id: uuid.UUID) -> ToolSpec:
    """Everything a computer needs to run something for the account: the only place where a login turns
    into what is sent to a device. Refuses while the account's proxy is down or no longer given to its
    owner, because without it the program would show the computer's own address."""
    row = session.get(Account, account_id)
    if row is None:
        raise AccountNotFound("账号不存在")
    proxy = None
    if row.proxy_id is not None:
        if (why := proxy_problems(session, [row]).get(row.id)) is not None:
            raise Conflict.because(why)
        found = proxies.endpoint(session, box, row.proxy_id)
        proxy = ProxySpec(
            kind=found.kind,
            host=found.host,
            port=found.port,
            username=found.username,
            password=found.password,
        )
    timezone, locale = region(session, row)
    share: dict[ShareGroup, bool] = {
        "history": row.share_history,
        "skills": row.share_skills,
        "mcp": row.share_mcp,
        "settings": True,
    }
    return ToolSpec(
        account=AccountSpec(
            id=row.id,
            provider=row.provider,
            email=row.email,
            identity=row.identity_key,
            existing=row.login_method == LoginMethod.EXISTING,
            share=[name for name, on in share.items() if on],
            timezone=timezone,
            locale=locale,
            cli_timezone=row.cli_timezone,
            api_key=secret(session, box, row.id) or None,
            base_url=row.base_url,
            options=dict(row.options),
        ),
        proxy=proxy,
    )


def read_soon(session: Session, account_id: uuid.UUID) -> None:
    """Have the quota read at the next opportunity: somebody has to decide and the numbers are old."""
    quota.hurry(session, account_id, utcnow())


def record_quota(
    session: Session, account_id: uuid.UUID, reading: QuotaReading, now: datetime | None = None
) -> None:
    """Take in a reading, whoever made it: a device, or an answer that passed through the gateway. One after
    the other: two at the same moment would both find that nobody has been told yet."""
    row = hold_row(session, Account, account_id)
    if row is None:
        return
    session.get(QuotaState, account_id, populate_existing=True)
    now = now or utcnow()
    chosen = settings_of(session, row.workspace_id)
    reading = _of_this_workspace(row, reading)
    before = quota.known(session, [row.id]).get(row.id, quota.NOTHING)
    by_hand = resetting.filled_by_hand(session, row.id, now)
    taken = quota.record(session, row.workspace_id, row.id, reading, now, expected=by_hand)
    if reading.error is not None and reading.error.code in SIGNED_OUT:
        set_status(session, row, AccountStatus.NEEDS_LOGIN, reading.error)
    elif reading.error is None:
        if row.status != AccountStatus.OK and row.kind != ProviderKind.API:  # a key is tried by itself
            set_status(session, row, AccountStatus.OK)
        row.plan = reading.plan or row.plan
    quota.plan_next(
        session,
        row.id,
        now,
        every=pace(row, chosen.quota_refresh_minutes),
        in_use=in_use(row, now),
        limit=chosen.low_quota_percent,
        least=BALANCE_EVERY if row.kind == ProviderKind.API else timedelta(0),
    )
    if taken:
        if _filled_up(before, quota.known(session, [row.id]).get(row.id, quota.NOTHING)):
            notifications.over(session, row.workspace_id, Category.QUOTA_LOW, row.id)
        _tell_low(session, row, chosen.low_quota_percent)
        _tell_balance(session, row, reading)
        if before.used_up() and not by_hand:  # whoever has just done that knows
            _tell_back(session, row)


def _of_this_workspace(row: Account, reading: QuotaReading) -> QuotaReading:
    """The first reading that tells the workspace completes what was noted before tools told it. Later ones
    have to be of the same: the numbers of another workspace are another quota, and are not taken over."""
    person, here = who.parts(row.identity_key)
    if not reading.workspace or not person:
        return reading
    if not here:
        row.identity_key = who.with_workspace(person, reading.workspace)
    elif here != reading.workspace:
        return QuotaReading(
            source=reading.source, observed_at=reading.observed_at, error=reason("other_workspace")
        )
    return reading


def _filled_up(before: quota.Known, after: quota.Known) -> bool:
    """A new period has begun. A number that goes up and down by a little says nothing of the kind."""
    was, left = before.tightest(), after.tightest()
    return was is not None and left is not None and left - was > quota.JUMP


def _tell_back(session: Session, row: Account) -> None:
    """Said when a reading shows it, not when the time of the reset has come: that is only a promise."""
    if row.paused or quota.known(session, [row.id]).get(row.id, quota.NOTHING).used_up():
        return
    notifications.notify_admins(
        session,
        row.workspace_id,
        Category.QUOTA_BACK,
        title=reason("note_quota_back", name=row.name),
        link=f"/w/{row.workspace_id}/accounts?id={row.identity_id}",
        ref_id=row.id,
        owner_id=row.owner_id,
        card=cards.back(session, row),
    )


def _tell_low(session: Session, row: Account, limit: int) -> None:
    """An account that is in no pool: nobody else watches it. Pools speak for their own."""
    left = quota.known(session, [row.id])[row.id].tightest()
    if left is None or left >= limit or row.paused:
        return
    if row.id in pools().pool_of(session, row.workspace_id):
        return
    notifications.notify_admins(
        session,
        row.workspace_id,
        Category.QUOTA_LOW,
        title=reason("note_quota_low", name=row.name, left=left),
        link=f"/w/{row.workspace_id}/accounts?id={row.identity_id}",
        ref_id=row.id,
        level="warning",
        quiet_for=LOW_AGAIN,
        owner_id=row.owner_id,
        card=cards.low(session, row, None),
    )


def _tell_balance(session: Session, row: Account, reading: QuotaReading) -> None:
    """Once, when it has gone below what somebody has set for it, and again only after it was above that."""
    state, left = session.get(QuotaState, row.id), reading.balance
    if state is None or left is None or row.balance_alert is None:
        return
    if left >= row.balance_alert:
        if state.balance_told:
            state.balance_told = False
            notifications.over(session, row.workspace_id, Category.QUOTA_LOW, row.id)
        return
    if state.balance_told or row.paused:
        return
    state.balance_told = True
    amount = next((w.amount for w in reading.windows if w.amount is not None), str(left))
    notifications.notify_admins(
        session,
        row.workspace_id,
        Category.QUOTA_LOW,
        title=reason("note_balance_low", name=row.name, amount=amount),
        link=f"/w/{row.workspace_id}/accounts?id={row.identity_id}",
        ref_id=row.id,
        level="warning",
        owner_id=row.owner_id,
        card=cards.low_balance(row, amount),
    )


# ---------------------------------------------------------------- adding


def check_limit(session: Session, workspace_id: uuid.UUID) -> None:
    limit = workspace.account_limit(session, workspace_id)
    if limit is not None and account_counts(session, [workspace_id]).get(workspace_id, 0) >= limit:
        raise Conflict(
            f"这个工作区最多 {limit} 个账号，已经满了", code="account_limit", params={"limit": limit}
        )


class WithProxy(Protocol):
    """A request that may name a proxy."""

    @property
    def proxy_id(self) -> uuid.UUID | None: ...
    @property
    def model_fields_set(self) -> set[str]: ...


def chosen_proxy(session: Session, workspace_id: uuid.UUID, data: WithProxy) -> uuid.UUID | None:
    """The proxy named in a request. Not named at all: the workspace's default. ``null``: none, direct."""
    if "proxy_id" in data.model_fields_set:
        return data.proxy_id
    return proxies.default_proxy(session, workspace_id)


def new_name(session: Session, workspace_id: uuid.UUID, found: Provider) -> str:
    """``Codex``, then ``Codex 2``: what an account is called until somebody names it."""
    taken = {r.name for r in _all(session, workspace_id)}
    base = found.descriptor.name
    return next(n for n in (base, *(f"{base} {i}" for i in range(2, 10_000))) if n not in taken)


def next_color(session: Session, workspace_id: uuid.UUID) -> str:
    """The slot of the palette that the fewest accounts have, so that lines can be told apart for as long
    as possible."""
    counts = dict.fromkeys(COLOR_SLOTS, 0)
    rows = session.execute(
        select(Account.color, func.count(func.distinct(Account.identity_id)))
        .where(Account.workspace_id == workspace_id, Account.color.in_(COLOR_SLOTS))
        .group_by(Account.color)
    )
    counts |= {color: count for color, count in rows}
    return min(COLOR_SLOTS, key=lambda slot: (counts[slot], slot))


def add(
    session: Session,
    ctx: WorkspaceContext,
    found: Provider,
    *,
    method: LoginMethod,
    name: str = "",
    proxy_id: uuid.UUID | None,
    device_id: uuid.UUID | None = None,
    color: str | None = None,
    draft: bool = False,
    belongs_to: Account | None = None,
) -> Account:
    """A new login: an account of its own, or another login of ``belongs_to``. ``proxy_id`` has to be
    given, so that no caller forgets to ask ``chosen_proxy``: an account goes direct only on purpose."""
    if belongs_to is None:
        check_limit(session, ctx.workspace_id)
        if proxy_id is not None:
            proxies.visible(session, ctx, proxy_id)
    row = Account(
        workspace_id=ctx.workspace_id,
        # An API key is the workspace's, a sign-in is the person's.
        owner_id=None if found.descriptor.kind == ProviderKind.API else ctx.user.id,
        provider=found.id,
        kind=found.descriptor.kind.value,
        login_method=method.value,
        name=name.strip()[:80] or new_name(session, ctx.workspace_id, found),
        color=color or next_color(session, ctx.workspace_id),
        proxy_id=proxy_id,
        device_id=device_id,
        draft=draft,
        tags=[],
        options=checked_options(found, {}),
        status=AccountStatus.UNKNOWN.value,
    )
    if belongs_to is not None:
        row.identity_id = belongs_to.identity_id
        for column in SHARED:
            setattr(row, column, getattr(belongs_to, column))
    session.add(row)
    session.flush()
    return row


def joined(
    session: Session, ctx: WorkspaceContext | None, row: Account, *, pool_id: uuid.UUID | None
) -> Reason | None:
    """The login works: it is in the list from now on, and in the pool chosen for it (unless whoever
    chose it has left the workspace meanwhile). Returns why it could not go into that pool: the pool may
    have changed while the user was signing in, and the sign-in counts all the same."""
    row.draft = False
    if row.kind != ProviderKind.API and use_of(row) == Use.WORK and _default(session, row) is None:
        row.is_default = True
    session.flush()
    if pool_id is None or ctx is None:
        return None
    try:
        with session.begin_nested():
            pools().join(session, ctx, pool_id, row.id)
    except AppError:
        return reason("not_in_pool")
    return None


def address(typed: str | None) -> str | None:
    """The address of a service as the user typed it, or an error they understand. Over the internet a key
    goes encrypted or not at all."""
    if not (typed or "").strip():
        return None
    try:
        return normalize_base_url(typed or "")
    except InvalidBaseURL:
        raise AppError.because(reason("base_url_invalid")) from None


def _change_address(row: Account, typed: str | None, *, with_key: bool) -> None:
    """A key goes only where it was entered for. Otherwise whoever may change an account could have a key
    that is never shown sent to a server of their own."""
    new = address(typed)
    before, after = (urlsplit(url or "").netloc.lower() for url in (row.base_url, new))
    if row.secret_sealed is not None and before != after and not with_key:
        raise Conflict.because(reason("base_url_needs_key"))
    row.base_url = new


def keep_key(box: SecretBox, row: Account, api_key: str) -> None:
    row.secret_sealed = box.seal(api_key, context=seal_context(row.id)) if api_key else None
    row.key_hint = key_hint(api_key) if api_key else None


# ---------------------------------------------------------------- changing


def update(
    session: Session, ctx: WorkspaceContext, account_id: uuid.UUID, data: AccountUpdate, box: SecretBox
) -> AccountOut:
    """Change what was given. Fields of the whole account go to all of its logins."""
    row = get(session, ctx, account_id)
    require_change(ctx, row)
    given = data.model_fields_set
    if given & OF_THE_TEAM:
        require_no_seat(session, row)
    group = logins(session, row, ctx)
    proxy_before = row.proxy_id
    if "proxy_id" in given:
        if data.proxy_id is not None and data.proxy_id != row.proxy_id:  # one that was taken back may stay
            proxies.visible(session, ctx, data.proxy_id)
            proxies.hold(session, ctx.workspace_id, data.proxy_id)
        _set_all(group, "proxy_id", data.proxy_id)
    for field in given & {"name", "color", "tags", "note", "cli_timezone"}:
        if (value := getattr(data, field)) is not None:
            _set_all(group, field, value.strip() if isinstance(value, str) else value)
    if "paused" in given and data.paused is not None:
        _pause(session, ctx, group, data.paused)
    for field in given & {"plan", "expires_on"}:
        setattr(row, field, getattr(data, field))
    if data.share is not None:
        row.share_skills, row.share_mcp, row.share_history = (
            data.share.skills,
            data.share.mcp,
            data.share.history,
        )
    if data.options is not None:
        row.options = checked_options(provider(row.provider), data.options)
    if "base_url" in given and row.kind == ProviderKind.API:
        _change_address(row, data.base_url, with_key=data.api_key is not None)
    if data.api_key is not None and row.login_method == LoginMethod.API_KEY:
        keep_key(box, row, data.api_key.strip())
        set_status(session, row, AccountStatus.UNKNOWN)
        quota.forget(session, row.id)
    if "balance_alert" in given and row.kind == ProviderKind.API:
        row.balance_alert = data.balance_alert
        if (state := session.get(QuotaState, row.id)) is not None:
            state.balance_told, state.next_at = False, None  # told at once if it is so already
    if data.models is not None and row.kind == ProviderKind.API:
        models().type_in(session, row, data.models)
    region_given = {name: getattr(data, name) for name in given & {"timezone", "locale"}}
    environments.change(session, row.workspace_id, row.identity_id, region_given)
    if row.proxy_id != proxy_before:
        note_environment(group, "env_proxy_changed")
    now = utcnow()
    if given & {"expires_on", "paused"}:
        for member in group if "paused" in given else (row,):
            expiring.tell(session, now, member.id)
    row.updated_at = now
    session.flush()
    changed = sorted(given - {"api_key", "paused"} | ({"api_key"} if data.api_key else set()))
    if changed:
        _audit(session, ctx, "account.updated", row, {"fields": changed})
    return account_out(session, ctx, row)


def models_of(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> AccountModels:
    return models().known(session, get(session, ctx, account_id).id)


def typed_models(session: Session, row: Account, before: Sequence[str] = ()) -> list[str]:
    """The names of models somebody has typed for an API key, see ``ports.Models.typed``."""
    return models().typed(session, row, before) if row.kind == ProviderKind.API else []


def _set_all(group: Iterable[Account], field: str, value: Any) -> None:
    for row in group:
        setattr(row, field, value)


def _pause(session: Session, ctx: WorkspaceContext, group: Sequence[Account], paused: bool) -> None:
    if all(r.paused == paused for r in group):
        return
    _set_all(group, "paused", paused)
    _audit(session, ctx, "account.paused" if paused else "account.resumed", group[0])


def checked_options(found: Provider, values: dict[str, Any]) -> dict[str, Any]:
    """The provider's own settings, checked by its own model. Nothing else looks at them."""
    if found.options_model is None:
        return {}
    try:
        return found.options_model.model_validate(values).model_dump(mode="json")
    except ValidationError as exc:
        details = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        raise AppError("这些设置不正确", code="options_invalid", details=details) from None


def note_environment(group: Iterable[Account], code: str) -> None:
    """Remember that what the vendor sees of the account has changed. Staying the same is safer."""
    now = utcnow()
    for row in group:
        row.environment_note = reason(code, date=now.date().isoformat())
        row.environment_changed_at = now


@environments.on_region_changed
def _region_changed(session: Session, workspace_id: uuid.UUID, identity_id: uuid.UUID) -> None:
    rows = select(Account).where(Account.workspace_id == workspace_id, Account.identity_id == identity_id)
    note_environment(session.scalars(rows), "env_region_changed")


def _default(session: Session, row: Account) -> Account | None:
    return session.scalar(
        select(Account).where(
            Account.workspace_id == row.workspace_id,
            Account.provider == row.provider,
            Account.is_default.is_(True),
        )
    )


def make_default(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> AccountOut:
    row = get(session, ctx, account_id)
    if use_of(row) != Use.WORK:
        raise Conflict("只有工作用的账号可以设为默认", code="default_not_possible")
    workspace.hold(session, ctx.workspace_id)
    session.refresh(row)
    current = _default(session, row)
    if current is not row:
        if current is not None:
            current.is_default = False
        row.is_default = True
        session.flush()
        _audit(session, ctx, "account.default_changed", row)
    return account_out(session, ctx, row)


# ---------------------------------------------------------------- removing


def delete(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> None:
    """Remove the whole account. The sign-in on its computer is deleted there too."""
    row = get(session, ctx, account_id)
    require_change(ctx, row)
    require_no_seat(session, row)
    group = logins(session, row, ctx)
    _audit(session, ctx, "account.deleted", row, {"providers": [r.provider for r in group]})
    for login in group:
        remove(session, login)


def delete_login(session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> None:
    """Remove one login of an account; the last one takes the account with it."""
    row = get(session, ctx, account_id)
    require_change(ctx, row)
    require_no_seat(session, row)
    _audit(session, ctx, "account.deleted", row, {"providers": [row.provider]})
    remove(session, row)


RemovedHandler = Callable[[Session, Account], None]
_removed: list[RemovedHandler] = []


def on_removed(handler: RemovedHandler) -> RemovedHandler:
    """``handler(session, row)`` before a login is deleted, for modules that keep something of it outside
    the database. When a handler fails, the login stays, so that nothing of it is left behind unseen."""
    _removed.append(handler)
    return handler


def page_state(session: Session, account_id: uuid.UUID, signed_in: bool, plan: str | None = None) -> None:
    """See ``sign_ins.page_state``; here because other modules reach this one only through its service."""
    from . import sign_ins  # it builds on this module

    sign_ins.page_state(session, account_id, signed_in, plan)


def hold(session: Session, *account_ids: uuid.UUID | None) -> bool:
    """Before something begins with these logins on a computer: none of them goes until that is written down.
    Whoever removes one waits, so the computer hears first what to do with it, and then to delete it. The
    other way round it would work with a sign-in that nobody has any more. ``False``: somebody was faster.

    The computer is held before (``devices.hold``), and what hangs on the logins is changed after."""
    wanted = {each for each in account_ids if each is not None}
    rows = select(Account.id).where(Account.id.in_(wanted)).order_by(Account.id)
    return len(session.scalars(rows.with_for_update(read=True, key_share=True)).all()) == len(wanted)


def remove(session: Session, row: Account) -> None:
    """Delete one login, here and on its computer."""
    if row.device_id is not None:
        devices.hold(session, row.device_id)
    if hold_row(session, Account, row.id, to_delete=True) is None:
        return  # somebody else was faster
    for handler in _removed:
        handler(session, row)
    if row.device_id is not None and row.login_method != LoginMethod.EXISTING:
        # Nobody else has this sign-in; leaving it behind would leave a key to the account on the disk.
        devices.send(
            session,
            row.device_id,
            "forget_account",
            {"provider": row.provider, "account_id": str(row.id)},
            None,
        )
    notifications.settle_about(session, row.workspace_id, row.id)
    session.delete(row)
    session.flush()
    if not logins(session, row):
        environments.forget(session, row.identity_id)


def _audit(
    session: Session, ctx: WorkspaceContext, action: str, row: Account, details: dict[str, Any] | None = None
) -> None:
    audit.record(
        session,
        ctx,
        action,
        target_type="account",
        target_id=row.id,
        target_label=row.name,
        account_id=row.id,
        proxy_id=row.proxy_id,
        details={"provider": row.provider, **(details or {})},
        private_to=row.owner_id,
    )


@workspace.on_member_going
def _hold_theirs(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
    rows = session.execute(
        select(Account.id, Account.device_id)
        .where(Account.workspace_id == workspace_id, Account.owner_id == user_id)
        .order_by(Account.id)
    ).all()
    for device_id in sorted({row.device_id for row in rows if row.device_id is not None}):
        devices.hold(session, device_id)
    for row in rows:
        hold_row(session, Account, row.id, to_delete=True)


@workspace.on_member_removed
def _member_left(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> None:
    """Their logins go from the workspace. On a computer of their own nothing is touched, the accounts are
    theirs; on one of the workspace's the sign-in is deleted, or it would stay behind for others to find."""
    rows = session.scalars(
        select(Account).where(Account.workspace_id == workspace_id, Account.owner_id == user_id)
    ).all()
    mine = select(devices.Device.id).where(
        devices.Device.workspace_id == workspace_id, devices.Device.owner_id == user_id
    )
    own = set(session.scalars(mine))
    for row in rows:
        if row.device_id in own:
            row.device_id = None  # nothing is sent there
        remove(session, row)


# ---------------------------------------------------------------- settings


def get_settings(session: Session, ctx: WorkspaceContext) -> AccountSettingsIO:
    return settings_of(session, ctx.workspace_id)


def save_settings(session: Session, ctx: WorkspaceContext, data: AccountSettingsIO) -> AccountSettingsIO:
    row = get_or_add(session, AccountSettings, ctx.workspace_id, **data.model_dump())
    row.quota_refresh_minutes = data.quota_refresh_minutes
    row.low_quota_percent = data.low_quota_percent
    row.updated_at = utcnow()
    session.flush()
    return data


# ---------------------------------------------------------------- for proxies and devices


class _ProxyUsers:
    """What the proxies module asks about accounts (``proxies.service.ProxyUsers``)."""

    def count(self, session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, int]:
        rows = session.execute(
            select(Account.proxy_id, func.count(func.distinct(Account.identity_id)))
            .where(
                Account.workspace_id == workspace_id,
                Account.proxy_id.is_not(None),
                Account.draft.is_(False),
            )
            .group_by(Account.proxy_id)
        )
        return {proxy_id: count for proxy_id, count in rows if proxy_id is not None}

    def move(
        self,
        session: Session,
        ctx: WorkspaceContext,
        from_id: uuid.UUID,
        to_id: uuid.UUID | None,
        *,
        pause: bool,
    ) -> int:
        """Take every account off a proxy that is about to go. Without another proxy they go direct
        only when the user said so; otherwise they are paused, never quietly exposed."""
        rows = list(
            session.scalars(
                select(Account).where(Account.workspace_id == ctx.workspace_id, Account.proxy_id == from_id)
            )
        )
        for row in rows:
            row.proxy_id = to_id
            row.paused = row.paused or pause
        note_environment(rows, "env_proxy_changed")
        session.flush()
        return len({r.identity_id for r in rows})

    def distribute(self, session: Session, ctx: WorkspaceContext, proxy_ids: Sequence[uuid.UUID]) -> int:
        """Give every account without a proxy the one that has the fewest."""
        if not proxy_ids:
            return 0
        load = {p: 0 for p in proxy_ids}
        load |= {p: n for p, n in self.count(session, ctx.workspace_id).items() if p in load}
        groups: dict[uuid.UUID, list[Account]] = {}
        for row in _all(session, ctx.workspace_id):
            if row.proxy_id is None:
                groups.setdefault(row.identity_id, []).append(row)
        for group in groups.values():
            chosen = min(proxy_ids, key=lambda p: load[p])
            load[chosen] += 1
            _set_all(group, "proxy_id", chosen)
            note_environment(group, "env_proxy_changed")
        session.flush()
        return len(groups)

    def exit_changed(self, session: Session, workspace_id: uuid.UUID, proxy_id: uuid.UUID) -> None:
        rows = session.scalars(
            select(Account).where(Account.workspace_id == workspace_id, Account.proxy_id == proxy_id)
        )
        note_environment(rows, "env_exit_changed")


class _DeviceAccounts:
    """What the devices module asks about accounts (``devices.service.connect_accounts``)."""

    def count(self, session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, int]:
        rows = session.execute(
            select(Account.device_id, func.count())
            .where(
                Account.workspace_id == workspace_id,
                Account.device_id.is_not(None),
                Account.draft.is_(False),
            )
            .group_by(Account.device_id)
        )
        return {device_id: count for device_id, count in rows if device_id is not None}

    def uses_provider(self, session: Session, workspace_id: uuid.UUID, provider: str) -> bool:
        """Whether there is an account of it: a tool somebody added must not go from under one."""
        found = select(Account.id).where(
            Account.workspace_id == workspace_id, Account.provider == provider, Account.draft.is_(False)
        )
        return session.scalar(found.limit(1)) is not None

    def sign_out(self, session: Session, device_id: uuid.UUID) -> None:
        for row in session.scalars(select(Account).where(Account.device_id == device_id)).all():
            remove(session, row)

    def api_target(
        self,
        session: Session,
        ctx: WorkspaceContext,
        box: SecretBox,
        account_id: uuid.UUID,
        protocols: tuple[GatewayProtocol, ...],
        tool_name: str,
    ) -> tuple[str, str, str, str]:
        require_manage(ctx)  # it writes the key where whoever has the computer can read it
        row = get(session, ctx, account_id)
        matched, resolved = key_address(row, protocols, tool_name)
        return row.name, matched, resolved, secret(session, box, row.id)


def key_address(
    row: Account, protocols: Sequence[GatewayProtocol], tool_name: str
) -> tuple[GatewayProtocol, str]:
    """Where a tool that speaks one of these protocols gets to with this API key, and with which of them. Ask
    ``require_manage`` first: whoever uses the computer the key is handed to can read it there."""
    if row.kind != ProviderKind.API:
        raise AppError.because(reason("tool_switch_needs_key", tool=tool_name))
    found = provider(row.provider)
    if found.gateway is None:
        raise AppError.because(reason("tool_switch_incompatible", account=row.name, tool=tool_name))
    upstream = found.gateway.configured(row.options)
    matched: GatewayProtocol | None = next((p for p in protocols if p in upstream.addresses), None)
    if matched is None:
        raise AppError.because(reason("tool_switch_incompatible", account=row.name, tool=tool_name))
    resolved = upstream.address(matched, row.base_url)
    if not resolved:
        raise AppError.because(reason("base_url_invalid"))
    return matched, resolved


proxies.connect_users(_ProxyUsers())
devices.connect_accounts(_DeviceAccounts())


def require_manage(ctx: WorkspaceContext) -> None:
    workspace.require(ctx, "accounts.manage")


def require_no_seat(session: Session, row: Account) -> None:
    """A seat is the team's. Its holder signs in, refreshes it and chooses how they work with it; what it
    is called, until when it is paid and that it goes is decided under 团队 → 席位."""
    if sharing.is_seat(session, row.id):
        raise Forbidden("这是团队给的席位，名称、到期日和收回都在「团队 → 席位」里", code="seat_of_the_team")


def require_change(ctx: WorkspaceContext, row: Account) -> None:
    """Refuse unless this member may change the account. A sign-in is its person's, whatever their role:
    nobody else can even see it, so nobody else could change it. API keys are the workspace's."""
    if row.owner_id is None or row.owner_id != ctx.user.id:
        require_manage(ctx)
