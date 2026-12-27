"""ThingPrism's own tools: what a connected program can ask about accounts, and the little it can do.

Names and descriptions are English in every interface language; they are written for a model. Answers
leave out what a model does not need and a stranger should not have: e-mail addresses, exit addresses,
proxy hosts and whole folder paths. What belongs to another member is left out as on the pages: every
question to another module is asked as the caller (``ctx``), never as the workspace.

What changes something is offered only to a program on this computer, with a token that was made for it.
"""

import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePosixPath, PureWindowsPath
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from thingprism.core.errors import Conflict
from thingprism.core.schemas import Reason
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import AccountOut
from thingprism.modules.devices import service as devices
from thingprism.modules.instances import service as instances
from thingprism.modules.instances.schemas import InstanceOut, SwitchIn
from thingprism.modules.pools import service as pools
from thingprism.modules.pools.schemas import PoolOut
from thingprism.modules.proxies import service as proxies
from thingprism.modules.usage import service as usage
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext

from .callers import Caller
from .reasons import reason
from .schemas import Access


class _Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Nothing(_Arguments):
    pass


class WhichAccounts(_Arguments):
    provider: str | None = Field(default=None, description="Only this provider, e.g. codex or claude.")


class WhichProvider(_Arguments):
    provider: str = Field(description="The provider's id, e.g. codex or claude.")


class WhichUsage(_Arguments):
    days: Literal[1, 7, 30] = Field(default=7, description="How many days, today included.")
    timezone: str = Field(default="UTC", description="IANA time zone in which a day begins.")


class WhichWindow(_Arguments):
    window_id: uuid.UUID = Field(description="The window's id from list_windows.")


class SwitchTo(WhichWindow):
    account_id: uuid.UUID = Field(description="The account's id from list_accounts.")
    keep_conversation: bool = Field(default=True, description="Go on with the current conversation.")


@dataclass(frozen=True, slots=True)
class Tool:
    name: str
    title: str
    description: str
    permission: str
    arguments: type[_Arguments]
    run: Callable[[Session, WorkspaceContext, Any], dict[str, Any]]
    changes: bool = False
    feature: Feature = Feature.ACCOUNTS
    """The same one that ``permission`` belongs to."""

    def describe(self) -> dict[str, Any]:
        schema = self.arguments.model_json_schema()
        schema.pop("title", None)
        for field in schema.get("properties", {}).values():
            field.pop("title", None)
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "inputSchema": schema,
            "annotations": {"readOnlyHint": not self.changes, "openWorldHint": False},
        }


def why_not(tool: Tool, caller: Caller) -> Reason | None:
    """Why this caller cannot use the tool, apart from the member's role."""
    if not tool.changes:
        return None
    if caller.is_app or not caller.here:
        return reason("mcp_only_here")
    return None if caller.access is Access.WRITE else reason("mcp_read_only")


def offered(caller: Caller) -> list[Tool]:
    held = workspace.permissions_of(caller.ctx)
    return [
        tool
        for tool in TOOLS
        if tool.feature in caller.ctx.features and tool.permission in held and why_not(tool, caller) is None
    ]


# ------------------------------------------------------------------ looking


def _list_accounts(session: Session, ctx: WorkspaceContext, asked: WhichAccounts) -> dict[str, Any]:
    found = accounts.list_accounts(session, ctx)
    return {"accounts": [_account(a) for a in found if asked.provider in (None, *_providers(a))]}


def _providers(account: AccountOut) -> list[str]:
    return [login.provider for login in account.logins]


def _account(account: AccountOut) -> dict[str, Any]:
    return {
        "id": str(account.id),
        "name": account.name,
        "provider": account.provider,
        "plan": account.plan,
        "status": account.status,
        "status_reason": _text(account.status_reason),
        "quota": _quota(account),
    }


def _quota(account: AccountOut) -> dict[str, Any] | None:
    """``None``: unknown, which is not the same as empty."""
    quota = account.quota
    if quota is None or not quota.windows:
        return None
    windows = [
        {"window": w.kind, "remaining_percent": w.remaining, "resets_at": _time(w.resets_at)}
        for w in quota.windows
    ]
    return {"windows": windows, "read_at": _time(quota.observed_at), "outdated": quota.stale}


def _recommend(session: Session, ctx: WorkspaceContext, asked: WhichProvider) -> dict[str, Any]:
    """The pools decide where there are any, since that is what would happen in ThingPrism itself."""
    accounts.provider(asked.provider)
    known = {a.id: a for a in accounts.list_accounts(session, ctx)}
    mine = [p for p in pools.list_pools(session, ctx) if p.provider == asked.provider]
    for pool in mine:
        account = known.get(pool.next_account_id) if pool.next_account_id else None
        if account is not None:
            return {"account": _account(account), "pool": pool.name, "reason": _text(pool.next_reason)}
    if mine:
        return {"account": None, **_nobody(mine)}
    best = _most_left(session, ctx, list(known.values()), asked.provider)
    return {"account": _account(best) if best is not None else None, "pool": None, "reason": None}


def _nobody(mine: list[PoolOut]) -> dict[str, Any]:
    back = [p.earliest_return_at for p in mine if p.earliest_return_at is not None]
    return {
        "pool": mine[0].name,
        "reason": _text(mine[0].next_reason),
        "earliest_return_at": _time(min(back, default=None)),
    }


def _most_left(
    session: Session, ctx: WorkspaceContext, known: list[AccountOut], provider: str
) -> AccountOut | None:
    """By the tightest window. Accounts nobody knows the quota of come last, but they do come."""

    def left(account: AccountOut) -> int:
        windows = account.quota.windows if account.quota is not None else []
        return min((w.remaining for w in windows if w.remaining is not None), default=-1)

    usable = [
        a
        for a in known
        if a.provider == provider and accounts.may_use(session, ctx, accounts.get(session, ctx, a.id)) is None
    ]
    return max(usable, key=left, default=None)


def _get_usage(session: Session, ctx: WorkspaceContext, asked: WhichUsage) -> dict[str, Any]:
    names = usage.Names(accounts=accounts.names(session, ctx), devices={})
    zone = usage.zone(asked.timezone)
    hidden = usage.hidden_from(session, ctx)
    found = usage.report(session, ctx.workspace_id, days=asked.days, tz=zone, names=names, hidden=hidden)
    return {
        "days": asked.days,
        "total": found.total.model_dump(),
        "requests": found.requests,
        "requests_without_token_counts": found.unknown_requests,
        "updated_at": _time(found.updated_at),
        "by_account": [row.model_dump(mode="json") for row in found.by_account[:50]],
        "by_model": [row.model_dump(mode="json") for row in found.by_model[:50]],
    }


def _list_proxies(session: Session, ctx: WorkspaceContext, _: Nothing) -> dict[str, Any]:
    return {
        "proxies": [
            {
                "id": str(proxy.id),
                "name": proxy.name,
                "state": proxy.state,
                "problem": _text(proxy.error),
                "country": proxy.exit.country if proxy.exit is not None else None,
                "latency_ms": proxy.latency_ms,
                "accounts": proxy.accounts,
                "checked_at": _time(proxy.checked_at),
            }
            for proxy in proxies.list_proxies(session, ctx)
        ]
    }


def _list_windows(session: Session, ctx: WorkspaceContext, _: Nothing) -> dict[str, Any]:
    names = {id: name for id, (name, _) in accounts.names(session, ctx).items()}
    found = instances.windows.listing(session, ctx)
    return {"windows": [_window(window, names) for window in found if window.mine]}


def _window(window: InstanceOut, names: Mapping[uuid.UUID, str]) -> dict[str, Any]:
    account = window.active_account_id or window.account_id
    return {
        "id": str(window.id),
        "name": window.name,
        "provider": window.provider,
        "project": _folder(window.working_dir),
        "state": window.state,
        "problem": _text(window.state_reason),
        "account_id": str(account) if account else None,
        "account": names.get(account) if account else None,
        "last_used_at": _time(window.last_used_at),
    }


# ------------------------------------------------------------------ changing


def _start_window(session: Session, ctx: WorkspaceContext, asked: WhichWindow) -> dict[str, Any]:
    _on_this_computer(session, ctx, asked.window_id)
    instances.start(session, ctx, asked.window_id)
    return _now(session, ctx, asked.window_id)


def _switch_account(session: Session, ctx: WorkspaceContext, asked: SwitchTo) -> dict[str, Any]:
    _on_this_computer(session, ctx, asked.window_id)
    accounts.get(session, ctx, asked.account_id)
    target = SwitchIn(account_id=asked.account_id, keep_conversation=asked.keep_conversation)
    instances.switch(session, ctx, asked.window_id, target)
    return _now(session, ctx, asked.window_id)


def _on_this_computer(session: Session, ctx: WorkspaceContext, window_id: uuid.UUID) -> None:
    """A program here does not get to open windows on somebody's other computer."""
    window = instances.windows.mine(session, ctx, window_id)
    here = devices.local(session, ctx.workspace_id)
    if here is None or window.device_id != here.id:
        raise Conflict.because(reason("mcp_only_here"))


def _now(session: Session, ctx: WorkspaceContext, window_id: uuid.UUID) -> dict[str, Any]:
    session.flush()
    names = {id: name for id, (name, _) in accounts.names(session, ctx).items()}
    return {"window": _window(instances.windows.read(session, ctx, window_id), names)}


# ------------------------------------------------------------------ small things


def _text(why: Reason | None) -> dict[str, str] | None:
    return {"code": why.code, "text": why.text} if why is not None else None


def _time(at: datetime | None) -> str | None:
    return at.isoformat() if at is not None else None


def _folder(path: str) -> str:
    return (PureWindowsPath(path) if "\\" in path else PurePosixPath(path)).name


TOOLS: tuple[Tool, ...] = (
    Tool(
        "list_accounts",
        "Accounts and quota",
        "List the AI accounts with their status and how much of each quota window is left. "
        "A quota of null means it is unknown, not used up.",
        "accounts.read",
        WhichAccounts,
        _list_accounts,
    ),
    Tool(
        "get_recommended_account",
        "Recommended account",
        "Which account of a provider should be used next, and why. When none can be used, account is "
        "null and earliest_return_at says when one comes back, if that is known.",
        "pools.read",
        WhichProvider,
        _recommend,
    ),
    Tool(
        "get_usage",
        "Token usage",
        "Tokens used over the last days, in total and by account and model. Requests whose provider "
        "reported no numbers are counted separately and are not part of the sums.",
        "usage.read",
        WhichUsage,
        _get_usage,
    ),
    Tool(
        "list_proxies",
        "Proxies",
        "List the proxies with their state, country and latency.",
        "proxies.read",
        Nothing,
        _list_proxies,
    ),
    Tool(
        "list_windows",
        "Windows",
        "List the work windows with their state and the account each one runs with.",
        "instances.read",
        Nothing,
        _list_windows,
    ),
    Tool(
        "start_window",
        "Start a window",
        "Open a work window on this computer. It starts in the background; list_windows shows its state.",
        "instances.use",
        WhichWindow,
        _start_window,
        changes=True,
    ),
    Tool(
        "switch_account",
        "Switch the account of a window",
        "Let a work window on this computer go on with another account.",
        "instances.use",
        SwitchTo,
        _switch_account,
        changes=True,
    ),
)
BY_NAME = {tool.name: tool for tool in TOOLS}
