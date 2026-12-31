"""Who may use a proxy, and what they get to know of it. Admins have all of them. A member has those that
were given to them (``modules.sharing``) and the workspace's default one, which an admin chose for every
new account. They use it through the workspace: where it is and how to sign in to it is not theirs."""

import uuid
from collections.abc import Collection

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.schemas import Reason
from thingprism.modules.sharing import service as sharing
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import ROLE_RANK, Role
from thingprism.modules.workspace.service import WorkspaceContext

from .models import Proxy, ProxySettings
from .reasons import reason
from .schemas import ProxyExit, ProxyOut


def manages(ctx: WorkspaceContext) -> bool:
    return "proxies.manage" in workspace.permissions_of(ctx)


def given(session: Session, workspace_id: uuid.UUID, user_id: uuid.UUID) -> set[uuid.UUID]:
    """The proxies a member who is not an admin may use."""
    usual = session.scalar(
        select(ProxySettings.default_proxy_id).where(ProxySettings.workspace_id == workspace_id)
    )
    return sharing.targets(session, workspace_id, user_id, "proxy") | (
        {usual} if usual is not None else set()
    )


def withheld(
    session: Session, workspace_id: uuid.UUID, uses: Collection[tuple[uuid.UUID, uuid.UUID]]
) -> dict[tuple[uuid.UUID, uuid.UUID], Reason]:
    """Of these (member, proxy), those where the member may not use the proxy, or no longer. What belongs to
    the member stands still then, with this reason: it keeps its proxy and never connects directly."""
    if not uses:
        return {}
    roles = workspace.member_ids(session, workspace_id)
    theirs: dict[uuid.UUID, set[uuid.UUID]] = {}
    out: dict[tuple[uuid.UUID, uuid.UUID], Reason] = {}
    for user_id, proxy_id in set(uses):
        role = roles.get(user_id)
        if role is not None and ROLE_RANK[role] >= ROLE_RANK[Role.ADMIN]:
            continue
        if user_id not in theirs:
            theirs[user_id] = given(session, workspace_id, user_id) if role is not None else set()
        if proxy_id not in theirs[user_id]:
            out[user_id, proxy_id] = reason("proxy_not_shared")
    return out


def public_name(row: Proxy) -> str:
    """Its name in what everybody may read. Until it has worked once, a proxy that nobody has named is
    called by its address."""
    named = not row.auto_named or row.exit_ip is not None
    return row.name if named else f"{row.kind.upper()} · {row.port}"


def for_a_member(proxy: ProxyOut, row: Proxy) -> ProxyOut:
    hidden = ("host", "port", "username", "password_hint", "same_exit_as", "backup_id", "quality")
    return proxy.model_copy(  # ``quality`` has the page about the exit address
        update=dict.fromkeys(hidden)
        | {"name": public_name(row), "exit": _place(proxy.exit), "pending_exit": _place(proxy.pending_exit)}
    )


def _place(exit: ProxyExit | None) -> ProxyExit | None:
    return exit.model_copy(update={"ip": None, "isp": None}) if exit is not None else None
