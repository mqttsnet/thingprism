"""``accounts.*``: platform accounts and the execution nodes they log in on.

Nothing here reaches a platform any other way than the login check the accounts page uses.
"""

import uuid
from collections.abc import Callable
from typing import Any

from pydantic import Field

from thingprism.core.errors import AppError
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import AccountUpdate, SessionKind

from ..schemas import Risk
from .base import Args, NoArgs, Tool, ToolContext, when


class ListAccounts(Args):
    platform: str = Field(default="", description="平台 ID；留空表示全部")
    status: str = Field(
        default="", description="active、logged_out、needs_verification 或 disabled；留空表示全部"
    )
    tag: str = Field(default="", max_length=40)


def _list_accounts(t: ToolContext, a: ListAccounts) -> dict[str, Any]:
    rows = accounts.list_accounts(t.session, t.ctx, platform=a.platform or None)
    rows = [r for r in rows if (not a.status or r.status == a.status) and (not a.tag or a.tag in r.tags)]
    return {
        "total": len(rows),
        "accounts": [
            {
                "id": r.id,
                "platform": r.platform,
                "name": r.name,
                "status": r.status,
                "status_label": r.status_label,
                "reason": r.status_reason,
                "paused": r.paused,
                "tags": r.tags,
                "owner": r.owner_name,
                "last_checked_at": when(r.last_checked_at),
                "checking": r.checking,
                "can_use": r.can_use,
                "link": t.link(f"accounts?account={r.id}"),
            }
            for r in rows[:100]
        ],
    }


def _list_runners(t: ToolContext, _: NoArgs) -> dict[str, Any]:
    runners = accounts.list_runners(t.session, t.ctx, embedded=t.embedded)
    return {
        "runners": [
            {
                "name": r.name,
                "kind": r.kind,
                "online": r.online,
                "last_seen_at": when(r.last_seen_at),
                "browser_profiles": r.environments,
            }
            for r in runners
        ],
        "link": t.link("runners"),
    }


class AccountIds(Args):
    account_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)


def _each_account(t: ToolContext, ids: list[uuid.UUID], act: Callable[[uuid.UUID], None]) -> dict[str, Any]:
    names = accounts.account_names(t.session, ids)
    done: list[str] = []
    skipped: list[dict[str, str]] = []
    for account_id in dict.fromkeys(ids):
        label = "·".join(reversed(names.get(account_id, ("", str(account_id)))))
        try:
            with t.session.begin_nested():
                accounts.get_account(t.session, t.ctx, account_id)
                act(account_id)
        except AppError as exc:
            skipped.append({"account": label, "reason": exc.message})
            continue
        done.append(label)
    return {"done": done, "skipped": skipped}


def _check_logins(t: ToolContext, a: AccountIds) -> dict[str, Any]:
    def act(account_id: uuid.UUID) -> None:
        accounts.start_session(t.session, t.ctx, account_id, SessionKind.CHECK)

    out = _each_account(t, a.account_ids, act)
    out["note"] = "检查在执行节点后台进行，通常一两分钟后可以用 list_accounts 查看结果"
    return out


class PauseAccounts(Args):
    account_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)
    paused: bool = Field(description="true 暂停，false 恢复")
    reason: str = Field(default="", max_length=200)


def _pause_accounts(t: ToolContext, a: PauseAccounts) -> dict[str, Any]:
    def act(account_id: uuid.UUID) -> None:
        if a.paused:
            accounts.pause_account(t.session, t.ctx, account_id, a.reason or "AI 任务暂停")
        else:
            accounts.resume_account(t.session, t.ctx, account_id)

    return _each_account(t, a.account_ids, act)


class TagAccounts(Args):
    account_ids: list[uuid.UUID] = Field(min_length=1, max_length=100)
    add: list[str] = Field(default_factory=list, max_length=10)
    remove: list[str] = Field(default_factory=list, max_length=10)


def _tag_accounts(t: ToolContext, a: TagAccounts) -> dict[str, Any]:
    add = [x.strip() for x in a.add if x.strip()]
    remove = {x.strip() for x in a.remove if x.strip()}

    def act(account_id: uuid.UUID) -> None:
        current = accounts.get_account(t.session, t.ctx, account_id).tags
        new = [x for x in current if x not in remove]
        new += [x for x in dict.fromkeys(add) if x not in new]
        if new != current:
            accounts.update_account(t.session, t.ctx, account_id, AccountUpdate(tags=new))

    return _each_account(t, a.account_ids, act)


CAPABILITIES = [
    Tool(
        "list_accounts",
        "列出账号",
        "列出平台账号和登录状态，可按平台、状态、标签筛选。",
        "accounts.read",
        ListAccounts,
        _list_accounts,
    ),
    Tool(
        "list_runners",
        "执行节点",
        "执行节点是否在线、最后联系时间。",
        "accounts.use",
        NoArgs,
        _list_runners,
        # Only reads: who may see the nodes is who may use accounts on them.
        lower_risk=Risk.READ,
    ),
    Tool(
        "check_logins",
        "检查登录",
        "在执行节点后台打开平台，检查账号是否仍然登录。和账号页的「检查登录」相同。",
        "accounts.use",
        AccountIds,
        _check_logins,
    ),
    Tool(
        "pause_accounts",
        "暂停或恢复账号",
        "暂停账号（不再执行发布）或恢复。",
        "accounts.use",
        PauseAccounts,
        _pause_accounts,
    ),
    Tool(
        "tag_accounts",
        "账号标签",
        "给账号加上或去掉标签。",
        "accounts.manage",
        TagAccounts,
        _tag_accounts,
        # Tags change only ThingPrism's own record of the account, not who may use it.
        lower_risk=Risk.WRITE,
    ),
]
