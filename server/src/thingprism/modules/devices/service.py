"""The computers of a workspace: who may use them, and what they are asked to do.

Other modules ask a computer for something with ``send`` and get the answer through a function they
registered with ``on_result``. A command waits in the database until its computer takes it, so it
survives a restart of either side; one that is never answered ends as failed, with a reason, and
its handler hears of that in the same way as of a real answer.

A person's own computer is theirs: ``require_use`` is the one place that decides whether a member may
do something on it, and every action goes through it. The computer checks once more by itself.
"""

import base64
import contextlib
import logging
import queue
import threading
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable, Collection, Iterator, Mapping
from datetime import datetime, timedelta
from functools import partial
from typing import Any, Protocol

from pydantic import ValidationError
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from thingprism.core import signed_in
from thingprism.core.bell import Bell, after_commit
from thingprism.core.crypto import SecretBox, SecretUnreadable
from thingprism.core.db import NoConnection, hold_row, only_waiting, step_again, utcnow
from thingprism.core.errors import AppError, BadGateway, Conflict, Forbidden, NotFound, Unauthorized
from thingprism.core.schemas import Reason
from thingprism.core.trace import current_trace_id, deliver
from thingprism.integrations.llm.shapes import Protocol as GatewayProtocol
from thingprism.integrations.providers.base import Provider
from thingprism.integrations.providers.common.custom_tool import provider_id
from thingprism.integrations.providers.registry import registry
from thingprism.modules.audit import service as audit
from thingprism.modules.identity import service as identity
from thingprism.modules.identity.schemas import PlatformRole, UserOut
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import (
    PROTOCOL,
    Ask,
    Command,
    CommandResult,
    Happened,
    Hello,
    Kind,
    RunState,
    WindowHere,
    WindowsHere,
    Work,
)

from . import clocks, leaving, reported
from .known_tools import LONGEST, custom_tools, newer_than, newest_versions, packages
from .known_tools import learn_custom_tools as learn_custom_tools
from .lines import Line as Line
from .lines import NoLine as NoLine
from .lines import lines as lines
from .models import Device, DeviceCommand, DeviceCustomTool
from .reasons import reason
from .schemas import (
    DeviceAllow,
    DeviceOut,
    DeviceRoute,
    DeviceTerminal,
    DeviceTool,
    DeviceUpdate,
    ExistingSignIn,
    ToolPackage,
    Use,
)

log = logging.getLogger("thingprism.devices")
ONLINE_WITHIN = timedelta(seconds=75)
"""A runner asks for work at least every half minute."""
SHORT, LONG = timedelta(minutes=3), timedelta(days=60)
MUST_HAPPEN = (
    Kind.FORGET_ACCOUNT,
    Kind.FORGET_WINDOW,
    Kind.FORGET_FOLDER,
    Kind.PAGE_FORGET,
    Kind.SIGN_IN_DROP,
    Kind.SIGN_IN_BACK,
    Kind.CONVERSATION_AWAY,
)
"""Whenever the computer is next switched on. What is asked for is gone from here already."""
ASK_SECONDS = 25.0
WAITS: dict[str, timedelta] = {
    **dict.fromkeys(MUST_HAPPEN, LONG),
    Kind.PAGE_OPEN: LONG,  # answers again when the page is closed
    Kind.SWITCH: timedelta(minutes=20),  # waits for the step the tool is in
    Kind.SIGN_IN: timedelta(minutes=15),
    Kind.CONVERSATION_PACK: timedelta(minutes=5),
    Kind.CONVERSATION_PLACE: timedelta(minutes=5),
    Kind.TOOL_INSTALL: LONGEST,
    Kind.TOOL_UPGRADE: LONGEST,
    Kind.LAUNCH: timedelta(minutes=15),  # may ask the user to close other windows first
}
"""How long a command may take, from asking to the last answer."""
BATCH = 20

# ------------------------------------------------------------------ ports for other modules


class Accounts(Protocol):
    """What this module asks about accounts, filled in by the accounts module."""

    def count(self, session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, int]: ...

    def uses_provider(self, session: Session, workspace_id: uuid.UUID, provider: str) -> bool:
        """Whether there are accounts of this provider. Its tool cannot be removed then."""
        ...

    def sign_out(self, session: Session, device_id: uuid.UUID) -> None:
        """Every sign-in made here for this computer goes, there as well."""
        ...

    def api_target(
        self,
        session: Session,
        ctx: WorkspaceContext,
        box: SecretBox,
        account_id: uuid.UUID,
        protocols: tuple[GatewayProtocol, ...],
        tool_name: str,
    ) -> tuple[str, str, str, str]:
        """Resolve ``(account_name, protocol, base_url, api_key)`` for writing a CLI config."""
        ...


class Windows(Protocol):
    """What the owner of a computer may do with its windows from a terminal there, filled in by the module of
    the windows. Nothing else can be done with what a computer signs in with."""

    def here(self, session: Session, device_id: uuid.UUID) -> WindowsHere: ...

    def open_here(self, session: Session, device_id: uuid.UUID, window_id: uuid.UUID) -> WindowHere: ...


ResultHandler = Callable[[Session, Device, str | None, dict[str, Any]], None]
RunHandler = Callable[[Session, Device, list[RunState]], None]

_accounts: Accounts | None = None
_windows: Windows | None = None
_results: dict[str, list[ResultHandler]] = defaultdict(list)
_runs: list[RunHandler] = []
_greetings: list[RunHandler] = []
_box: SecretBox | None = None
_container = False


def configure(*, box: SecretBox, container: bool = False) -> None:
    """Called once at start: payloads may hold passwords and are sealed while they wait. ``container``:
    this server runs in one, where official tools cannot be."""
    global _box, _container
    _box, _container = box, container


def connect_accounts(accounts: Accounts) -> None:
    global _accounts
    _accounts = accounts


def connect_windows(windows: Windows) -> None:
    global _windows
    _windows = windows


def windows() -> Windows:
    if _windows is None:  # pragma: no cover - the app imports the windows before it answers anything
        raise RuntimeError("modules.instances.service has not been imported")
    return _windows


def uses_provider(session: Session, workspace_id: uuid.UUID, provider: str) -> bool:
    return _accounts is not None and _accounts.uses_provider(session, workspace_id, provider)


def resolve_api_target(
    session: Session,
    ctx: WorkspaceContext,
    account_id: uuid.UUID,
    protocols: tuple[GatewayProtocol, ...],
    tool_name: str,
) -> tuple[str, str, str, str]:
    if _accounts is None or _box is None:
        raise AppError("无法读取账号配置", code="accounts_unavailable")
    return _accounts.api_target(session, ctx, _box, account_id, protocols, tool_name)


def on_result(kind: str) -> Callable[[ResultHandler], ResultHandler]:
    """``handler(session, device, ref, result)`` for every answer to commands of this kind. A sign-in
    answers several times. When a command fails on the way, the result says so in the kind's own shape."""

    def register(handler: ResultHandler) -> ResultHandler:
        _results[kind].append(handler)
        return handler

    return register


def on_greeting(handler: RunHandler) -> RunHandler:
    """``handler(session, device, runs)`` when a computer has connected and listed all its windows."""
    _greetings.append(handler)
    return handler


def on_runs(handler: RunHandler) -> RunHandler:
    """``handler(session, device, runs)`` for windows that changed on a computer without being asked."""
    _runs.append(handler)
    return handler


# ------------------------------------------------------------------ waking whoever waits for work


bell = Bell()

# ------------------------------------------------------------------ finding computers


def get(session: Session, workspace_id: uuid.UUID, device_id: uuid.UUID) -> Device:
    row = session.get(Device, device_id)
    if row is None or row.workspace_id != workspace_id or row.leaving_at is not None:
        raise NotFound("这台电脑不存在", code="device_gone")
    return row


def local(session: Session, workspace_id: uuid.UUID) -> Device | None:
    """The computer this server runs on."""
    return session.scalar(
        select(Device).where(Device.workspace_id == workspace_id, Device.kind == "embedded")
    )


def online(session: Session, device_id: uuid.UUID) -> bool:
    row = session.get(Device, device_id)
    return row is not None and is_online(row, utcnow())


def online_among(session: Session, device_ids: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """For a whole list, asked once."""
    now = utcnow()
    rows = session.scalars(select(Device).where(Device.id.in_(set(device_ids))))
    return {row.id for row in rows if is_online(row, now)}


def is_online(row: Device, now: datetime) -> bool:
    return row.last_seen_at is not None and now - row.last_seen_at < ONLINE_WITHIN


def count_remote(session: Session) -> int:
    """Other computers, over all workspaces: they must be updated together with this one."""
    return session.scalar(select(func.count()).select_from(Device).where(Device.kind != "embedded")) or 0


# ------------------------------------------------------------------ who may use one


LOOKS = frozenset(
    {
        Kind.DETECT,
        Kind.QUOTA,
        Kind.USAGE_READ,
        Kind.CONVERSATIONS,
        Kind.LAST_WORDS,
        Kind.TOOLKIT_SCAN,
        Kind.PROXY_CHECK,
        Kind.STOP,
        Kind.SIGN_IN_CANCEL,
        Kind.SIGN_IN_DROP,
        Kind.SIGN_IN_BACK,
        Kind.FORGET_ACCOUNT,
        Kind.FORGET_WINDOW,
        Kind.FORGET_FOLDER,
        Kind.PAGE_FORGET,
    }
)
"""What the server asks by itself: to look, to end something, to clean up."""
RUNS = frozenset(Kind) - LOOKS
"""Everything else is done for a person, and ``send`` wants to know for whom. A new kind is among these
until it is put above."""


def _only_looks(kind: str, payload: dict[str, Any]) -> bool:
    if kind == Kind.TOOLKIT_SCAN:
        # One starts an MCP server, to see whether it answers; the other reads what somebody has saved.
        return "check" not in payload and "cc_switch" not in payload
    if kind == Kind.QUOTA:
        return "reset" not in payload  # that uses something up, which somebody has to have said
    if kind == Kind.PAGE_ACT:
        return payload.get("action") == "close"
    if kind == Kind.CONVERSATION_AWAY:
        return "number" in payload  # with it only what we have put there is taken back
    return kind in LOOKS


def _is_open_to(row: Device, user_id: uuid.UUID | None) -> bool:
    return row.access == "workspace" or (row.owner_id is not None and row.owner_id == user_id)


def _allows(row: Device, what: Use) -> bool:
    if row.kind == "peer":
        return bool(row.granted.get(what))
    return bool(getattr(row, f"allow_{what}"))


def require_use(session: Session, device_id: uuid.UUID, user_id: uuid.UUID | None, what: Use) -> Device:
    """Raises ``Forbidden`` unless this person may do ``what`` on the computer: it is theirs or opened to
    the workspace, and it allows that. The member's role is checked by the route.

    The server's own computer is looked at by everybody, and used only by whoever runs the server: what is
    started there runs with everything the server has, the data of every workspace included. No setting
    and no role in a workspace opens it."""
    row = session.get(Device, device_id)
    if row is None:
        raise NotFound("这台电脑不存在", code="device_gone")
    if what != "view":
        _keep_the_server(session, row, user_id)
    if not _is_open_to(row, user_id):
        raise Forbidden.because(reason("device_private", name=row.label))
    if not _allows(row, what):
        raise Forbidden.because(reason("device_not_allowed", name=row.label))
    return row


def _keep_the_server(session: Session, row: Device, user_id: uuid.UUID | None) -> None:
    if row.kind == "embedded" and not identity.runs_the_server(session, user_id):
        raise Forbidden.because(reason("device_is_servers_own"))


def usual(session: Session, ctx: WorkspaceContext) -> Device | None:
    """Where this member works when no computer is named: the server's own for whoever runs the server,
    else one of theirs, the one that was there last. ``None``: they have to connect one first."""
    here = local(session, ctx.workspace_id)
    if here is not None and belongs_to(here, ctx.user):
        return here
    mine = select(Device).where(Device.workspace_id == ctx.workspace_id, Device.owner_id == ctx.user.id)
    return max(session.scalars(mine), key=lambda d: d.last_seen_at or d.created_at, default=None)


def require_own(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID) -> Device:
    """For deciding which programs a computer runs. That is up to the person whose computer it is, however
    far they opened it to others: a program put in the place of a tool would run as them, in their windows
    too."""
    row = get(session, ctx.workspace_id, device_id)
    require_use(session, device_id, ctx.user.id, "manage")
    if not belongs_to(row, ctx.user):
        raise Forbidden.because(reason("device_owner_only"))
    return row


def require_run(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID) -> Device:
    get(session, ctx.workspace_id, device_id)
    return require_use(session, device_id, ctx.user.id, "run")


def require_online(session: Session, device_id: uuid.UUID) -> Device:
    row = session.get(Device, device_id)
    if row is None:
        raise NotFound("这台电脑不存在", code="device_gone")
    if not is_online(row, utcnow()):
        why = other_version(row.protocol, row.label) or reason("device_offline", name=row.label)
        raise Conflict.because(why)
    return row


def usable_by(session: Session, ctx: WorkspaceContext) -> set[uuid.UUID]:
    """The computers whose accounts, windows and conversations this member may see."""
    rows = session.execute(
        select(Device.id).where(
            Device.workspace_id == ctx.workspace_id,
            Device.leaving_at.is_(None),
            or_(Device.access == "workspace", Device.owner_id == ctx.user.id),
        )
    )
    return {row.id for row in rows}


def belongs_to(row: Device, user: UserOut) -> bool:
    """Whose computer it is, which is more than being allowed to use it. The one the server runs on is that
    of the super administrator: in the desktop app it is their own, with all that was on it before."""
    if row.owner_id is not None:
        return row.owner_id == user.id
    return row.kind == "embedded" and user.platform_role is PlatformRole.SUPERADMIN


def owned_by(session: Session, ctx: WorkspaceContext) -> set[uuid.UUID]:
    rows = session.scalars(select(Device).where(Device.workspace_id == ctx.workspace_id))
    return {row.id for row in rows if belongs_to(row, ctx.user)}


# ------------------------------------------------------------------ the list


def listing(session: Session, ctx: WorkspaceContext) -> list[DeviceOut]:
    rows = session.scalars(
        select(Device).where(Device.workspace_id == ctx.workspace_id, Device.leaving_at.is_(None))
    ).all()
    counts = _accounts.count(session, ctx.workspace_id) if _accounts else {}
    installing, newest = packages(session, ctx.workspace_id, utcnow()), newest_versions(session)
    shown = [out(row, ctx, counts.get(row.id, 0), installing.get(row.id, []), newest) for row in rows]
    return sorted(shown, key=lambda d: (not d.is_this, not d.mine, d.name.lower()))


def read(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID) -> DeviceOut:
    row = get(session, ctx.workspace_id, device_id)
    counts = _accounts.count(session, ctx.workspace_id) if _accounts else {}
    installing = packages(session, ctx.workspace_id, utcnow())
    return out(row, ctx, counts.get(row.id, 0), installing.get(row.id, []), newest_versions(session))


def out(
    row: Device,
    ctx: WorkspaceContext,
    accounts: int,
    installing: list[ToolPackage],
    newest: Mapping[str, str],
) -> DeviceOut:
    now = utcnow()
    mine = _is_open_to(row, ctx.user.id)
    this = row.kind == "embedded"
    here = [DeviceRoute(kind="self", latency_ms=0)]
    return DeviceOut(
        id=row.id,
        name=row.name,
        kind=row.kind,  # type: ignore[arg-type]
        os=row.os if mine else "",
        version=row.version if mine else "",
        is_this=this,
        container=this and _container and not row.tools,
        problem=other_version(row.protocol, row.label) if mine else None,
        clock=clocks.note(row.clock_ahead) if mine else None,
        online=is_online(row, now),
        last_seen_at=row.last_seen_at if mine else None,
        owner_id=row.owner_id,
        access=row.access,  # type: ignore[arg-type]
        mine=mine,
        route="self" if this else row.route if mine else None,  # type: ignore[arg-type]
        routes=(here if this else [DeviceRoute.model_validate(r) for r in row.routes]) if mine else [],
        tools=[DeviceTool.model_validate(t | {"newer_version": newer_than(t, newest)}) for t in row.tools]
        if mine
        else [],
        packages=installing if belongs_to(row, ctx.user) else [],
        terminals=[DeviceTerminal.model_validate(t) for t in row.terminals] if mine else [],
        accounts=accounts if mine else 0,
        allow=_allowed(row, ctx),
        granted=_granted(row) if row.kind == "peer" and mine else None,
        keep_awake=row.keep_awake and mine,
        awake=row.awake if mine else None,  # type: ignore[arg-type]
    )


def _allowed(row: Device, ctx: WorkspaceContext) -> DeviceAllow:
    if row.kind == "embedded" and not belongs_to(row, ctx.user):
        return DeviceAllow(view=row.allow_view, run=False, manage=False)
    return DeviceAllow(view=row.allow_view, run=row.allow_run, manage=row.allow_manage)


def other_version(protocol: int | None, name: str = "") -> Reason | None:
    """Why a computer with this version cannot work for us; ``None``: it can."""
    if protocol is None or protocol == PROTOCOL:
        return None
    older = protocol < PROTOCOL
    if name:
        return reason("device_older" if older else "device_newer", name=name)
    return reason("computer_older" if older else "server_older")


def channel_context(device_id: uuid.UUID) -> str:
    return f"device-channel:{device_id}"


def channel_key(session: Session, device_id: uuid.UUID) -> bytes | None:
    """What messages of this computer are sealed with when they come without HTTPS."""
    sealed = session.scalar(select(Device.peer_secret_sealed).where(Device.id == device_id))
    if not sealed or _box is None:
        return None
    try:
        return base64.b64decode(_box.open(sealed, context=channel_context(device_id)))
    except SecretUnreadable:
        return None


def turned_away(session: Session, device_id: uuid.UUID, hello: Hello) -> Reason:
    """It called, and speaks another version. The page of the computers says so until it is updated."""
    row = session.get_one(Device, device_id)
    row.protocol, row.version = hello.protocol, hello.version
    return other_version(hello.protocol) or reason("computer_older")


def _granted(row: Device) -> DeviceAllow:
    return DeviceAllow(**{what: bool(row.granted.get(what)) for what in ("view", "run", "manage")})


def change(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, data: DeviceUpdate) -> DeviceOut:
    row = get(session, ctx.workspace_id, device_id)
    owners = data.access is not None or data.allow is not None or data.keep_awake is not None
    _require_owner(ctx, row, widening=owners)
    changed = data.model_dump(exclude_none=True)
    if row.kind == "embedded" and (data.access is not None or data.allow is not None):
        raise Conflict.because(reason("device_is_servers_own"))
    if data.name is not None:
        row.name = data.name.strip()
    if data.access is not None:
        if data.access == "workspace" and row.access != "workspace" and data.allow is None:
            # Opened is opened for using it. Accounts on it are another matter, and another yes.
            row.allow_manage = False
        row.access = data.access
    if data.allow is not None:
        row.allow_view, row.allow_run, row.allow_manage = data.allow.view, data.allow.run, data.allow.manage
    if data.keep_awake is not None:
        same = Device.kind == "embedded" if row.kind == "embedded" else Device.id == row.id
        for each in session.scalars(select(Device).where(same)):  # one computer, a row in every workspace
            each.keep_awake = data.keep_awake
            ring_after_commit(session, each.id)
    if data.access is not None or data.allow is not None:
        signed_in.ended(session, [device_id])  # who looks into a window there is asked again
    row.updated_at = utcnow()
    session.flush()
    _audit(session, ctx, "device.updated", row, changed)
    return read(session, ctx, device_id)


def _require_owner(ctx: WorkspaceContext, row: Device, *, widening: bool) -> None:
    """Nobody opens someone else's computer to others, whatever their role. An administrator may give
    it another name, or disconnect it."""
    if row.owner_id is not None and row.owner_id == ctx.user.id:
        return
    if widening and row.kind != "embedded":
        raise Forbidden.because(reason("device_private", name=row.label))
    workspace.require(ctx, "devices.manage")


def remove(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, *, sign_out: bool = False) -> None:
    """Disconnect a computer. Its token stops working at once, and the sign-ins stay where they are.
    ``sign_out``: one that was sold or lost. It deletes them as soon as it is online, and is let in for
    that alone (``leaving``)."""
    row = get(session, ctx.workspace_id, device_id)
    if row.kind == "embedded":
        raise Conflict.because(reason("device_is_server"))
    _require_owner(ctx, row, widening=False)
    leaving.take(session, row)
    _audit(session, ctx, "device.removed", row, {"sign_out": True} if sign_out else {})
    if sign_out and _accounts is not None:
        _accounts.sign_out(session, device_id)
    leaving.let_go(session, row)


def _audit(
    session: Session, ctx: WorkspaceContext, action: str, row: Device, details: dict[str, Any]
) -> None:
    audit.record(
        session, ctx, action, target_type="device", target_id=row.id, target_label=row.label, details=details
    )


# ------------------------------------------------------------------ tools of a computer


def existing_sign_ins(
    session: Session, workspace_id: uuid.UUID, device_id: uuid.UUID | None
) -> list[ExistingSignIn]:
    """From the last scan. The caller leaves out computers the member may not see (``usable_by``)."""
    query = select(Device).where(Device.workspace_id == workspace_id)
    if device_id is not None:
        query = query.where(Device.id == device_id)
    return [
        ExistingSignIn.model_validate(found | {"device_id": row.id})
        for row in session.scalars(query)
        for found in row.sign_ins
    ]


def scan(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID) -> uuid.UUID:
    row = require_run(session, ctx, device_id)
    require_online(session, device_id)
    return send(session, row.id, Kind.DETECT, {}, None)


@on_result(Kind.DETECT)
def _detected(session: Session, device: Device, _ref: str | None, result: dict[str, Any]) -> None:
    if not isinstance(result.get("tools"), list):
        return  # it failed: what was found last time stays
    device.tools = result["tools"]
    device.terminals = result.get("terminals") or []
    device.sign_ins = result.get("sign_ins") or []
    device.updated_at = utcnow()


def _tools_only(session: Session, device: Device, _ref: str | None, result: dict[str, Any]) -> None:
    if not isinstance(result.get("tools"), list):
        return
    device.tools = result["tools"]
    device.updated_at = utcnow()


on_result(Kind.TOOL_INSTALL)(_tools_only)
on_result(Kind.TOOL_UPGRADE)(_tools_only)
on_result(Kind.TOOL_APPLY_ACCOUNT)(_tools_only)
on_result(Kind.TOOL_REVERT_ACCOUNT)(_tools_only)


# ------------------------------------------------------------------ commands


def send(
    session: Session,
    device_id: uuid.UUID,
    kind: str,
    payload: dict[str, Any],
    ref: str | None,
    *,
    by: uuid.UUID | None = None,
    origin: tuple[uuid.UUID, uuid.UUID] | None = None,
    trace_id: str | None = None,
) -> uuid.UUID:
    """Ask a computer to do something. The answer comes to the ``on_result`` functions of ``kind``.

    ``by``: the person it is done for, also when it is done later or by a rule of theirs. Everything that
    reaches a computer goes through here, so this is where the server's own computer is kept: what is not
    in ``LOOKS`` and names nobody is refused there, whatever was checked or forgotten before. ``trace_id``:
    of the action it belongs to, when that is not the one going on right now."""
    row = session.get(Device, device_id)
    if row is None:
        raise NotFound("这台电脑不存在", code="device_gone")
    if not _only_looks(kind, payload):
        _keep_the_server(session, row, by)
    command = DeviceCommand(
        workspace_id=row.workspace_id,
        device_id=device_id,
        kind=str(kind),
        ref=ref,
        trace_id=trace_id or current_trace_id(),
        expires_at=utcnow() + WAITS.get(str(kind), SHORT),
        origin_device_id=origin[0] if origin else None,
        origin_command_id=origin[1] if origin else None,
    )
    session.add(command)
    session.flush()
    # Programs the user pointed at go along with everything, since any command may need one; and so do
    # the tools they added, which the computer knows from nowhere else.
    whole = Command(
        id=command.id, kind=Kind(kind), ref=ref, trace_id=command.trace_id, workspace_id=row.workspace_id,
        payload={
            **payload,
            "tool_paths": dict(row.tool_paths),
            "custom_tools": [t.model_dump(mode="json") for t in custom_tools(session, device_id)],
        },
    )  # fmt: skip
    command.payload_sealed = _seal(whole, command.id)
    ring_after_commit(session, device_id)
    return command.id


def custom_providers(session: Session, ctx: WorkspaceContext) -> list[Provider]:
    """Tools added by a command, on the computers this member may use."""
    rows = session.scalars(
        select(DeviceCustomTool)
        .where(
            DeviceCustomTool.workspace_id == ctx.workspace_id,
            DeviceCustomTool.device_id.in_(usable_by(session, ctx)),
        )
        .order_by(DeviceCustomTool.name)
    )
    found = [registry.get(provider_id(row.id)) for row in rows]
    return [provider for provider in found if provider is not None]


def ask(
    session: Session,
    device_id: uuid.UUID,
    kind: Kind,
    payload: dict[str, Any],
    ref: str | None = None,
    *,
    by: uuid.UUID | None = None,
    seconds: float = ASK_SECONDS,
) -> dict[str, Any]:
    """Ask a computer and wait for its answer: a dialog is open and shows it at once. The answer is handed
    over in memory and written nowhere. What has to be written down goes into an ``on_result`` function all
    the same, since the answer may come after nobody waits any longer; it has run when this returns.

    It commits, and what was read before is old afterwards (``core.db.only_waiting``)."""
    name = require_online(session, device_id).label
    with places.one(device_id, name):
        command_id = send(session, device_id, kind, payload, ref, by=by)
        answer = _waiting[command_id] = queue.SimpleQueue()
        try:
            session.commit()  # the computer sees the command only now
            with only_waiting(session):
                result = answer.get(timeout=seconds)
        except queue.Empty:
            raise BadGateway.because(reason("device_silent", name=name)) from None
        finally:
            del _waiting[command_id]
    if result.get("reason"):
        raise AppError.because(Reason.model_validate(result["reason"]))
    return result


_waiting: dict[uuid.UUID, "queue.SimpleQueue[dict[str, Any]]"] = {}
"""Who waits in ``ask``. In this process, which is the only one."""


class _Places:
    """For the requests that wait for a computer. Each has a thread of its own that does nothing but wait, so
    there is only so much room; and a computer that does not answer must not take it from those who ask
    another one."""

    ALL = 200
    FOR_ONE = 20

    def __init__(self) -> None:
        self._taken: Counter[uuid.UUID] = Counter()
        self._lock = threading.Lock()

    @contextlib.contextmanager
    def one(self, device_id: uuid.UUID, name: str) -> Iterator[None]:
        with self._lock:
            if self._taken[device_id] >= self.FOR_ONE:  # so many questions, and no answer to any
                raise BadGateway.because(reason("device_silent", name=name))
            if self._taken.total() >= self.ALL:
                raise NoConnection("too many requests wait for computers")
            self._taken[device_id] += 1
        try:
            yield
        finally:
            with self._lock:
                self._taken[device_id] -= 1
                self._taken += Counter()  # without those nobody waits for


places = _Places()


def ring_after_commit(session: Session, device_id: uuid.UUID) -> None:
    bell.ring_after_commit(session, device_id)


def _seal(command: Command, command_id: uuid.UUID) -> str:
    if _box is None:
        raise RuntimeError("devices.service.configure(box=…) was not called")
    return _box.seal(command.model_dump_json(), context=f"device-command:{command_id}")


def _open(row: DeviceCommand) -> Command | None:
    try:
        return Command.model_validate_json(
            _box.open(row.payload_sealed, context=f"device-command:{row.id}") if _box else ""
        )
    except (SecretUnreadable, ValidationError):
        return None


def hold(session: Session, device_id: uuid.UUID) -> Device | None:
    """The computer, which nobody removes until this transaction ends. Whoever changes commands takes the
    computer first: one transaction that begins with the commands and one that begins with the computer
    would wait for each other, and PostgreSQL would end one of them. SQLite writes one at a time anyway."""
    lock = {"read": True, "key_share": True}
    return session.get(Device, device_id, with_for_update=lock, populate_existing=True)


def next_commands(session: Session, device_id: uuid.UUID, ask: Ask) -> Work:
    """What the computer should do now. What it was given before and does not know of is given again:
    the answer that carried it was lost."""
    device = hold(session, device_id)
    if device is None:  # disconnected while it was waiting
        raise Unauthorized("这台电脑已经断开，请重新连接", code="invalid_runner_token")
    if ask.awake != device.awake:
        device.awake = ask.awake
    known = set(ask.working)
    rows = session.scalars(
        select(DeviceCommand)
        .where(
            DeviceCommand.device_id == device_id,
            DeviceCommand.state.in_(("queued", "sent")),
            # Nobody waits for it any more: what was asked for then is not begun when the computer is back.
            or_(DeviceCommand.expires_at > utcnow(), DeviceCommand.id.in_(known)),
        )
        .order_by(DeviceCommand.id)
        .limit(BATCH + len(known))
    ).all()
    commands: list[Command] = []
    for row in rows:
        if row.id in known:
            continue
        command = _open(row)
        if command is None:
            row.state, row.finished_at = "failed", utcnow()
            continue
        row.state, row.sent_at = "sent", utcnow()
        commands.append(command)
    return Work(commands=commands[:BATCH], keep_awake=device.keep_awake)


def answer(session: Session, device_id: uuid.UUID, result: CommandResult) -> None:
    """An answer of a computer. Late and repeated ones change nothing."""
    device = hold(session, device_id)
    row = session.get(DeviceCommand, result.id)
    if row is None or row.device_id != device_id or row.state not in ("queued", "sent"):
        return
    if result.final:
        row.state, row.finished_at = "done" if result.ok else "failed", utcnow()
        row.payload_sealed = ""  # it may have held a password; it is not needed any more
    if device is None or device.leaving_at is not None:
        session.flush()
        leaving.finish(session, device)  # nobody here waits for the answer
        return
    _tell(session, row, clocks.answer_in_our_time(result, device.clock_ahead or 0))


def _tell(session: Session, row: DeviceCommand, result: CommandResult) -> None:
    if row.origin_device_id is not None:
        # Asked by a paired computer: it fetches the answer, nobody here waits for it.
        answer_there = result.model_copy(update={"id": row.origin_command_id})
        row.answers = [*row.answers, answer_there.model_dump(mode="json")]
        ring_after_commit(session, row.origin_device_id)
        return
    device = session.get(Device, row.device_id)
    if device is None:
        return
    content = result.result or _failed_shape(row.kind, result.reason)
    if (waiting := _waiting.get(row.id)) is not None:
        after_commit(session, lambda: waiting.put(content))
    for handler in _results.get(row.kind, ()):
        try:
            step_again(session, partial(handler, session, device, row.ref, content))
        except Exception:
            # One module's mistake must not make the computer send its answer for ever.
            log.exception("handling the answer to %s failed", row.kind)


def _failed_shape(kind: str, why: Reason | None) -> dict[str, Any]:
    """What a handler gets when a command failed before the computer could answer in its own words."""
    told = why.model_dump() if why else None
    return {
        "ok": False,
        "state": "failed",
        "reason": told,
        "error": told,
        "windows": [],
        "source": "device",
        "observed_at": utcnow().isoformat(),
    }


def last_states(session: Session, refs: Collection[str], kinds: Collection[str]) -> dict[str, str]:
    """How the last command of these kinds about each of these stands (``DeviceCommand.state``). Not there:
    there was none, or it was answered more than a day ago."""
    found = (
        select(DeviceCommand.ref, DeviceCommand.state)
        .where(DeviceCommand.ref.in_(refs), DeviceCommand.kind.in_([str(k) for k in kinds]))
        .order_by(DeviceCommand.id)
    )
    return {ref: state for ref, state in session.execute(found) if ref is not None}


def was_handed_over(session: Session, ref: str) -> bool:
    """Whether the computer has been given the last command about this, so that it may have begun."""
    last = select(DeviceCommand.sent_at).where(DeviceCommand.ref == ref).order_by(DeviceCommand.id.desc())
    return session.scalar(last.limit(1)) is not None


def still_to_do(session: Session, device_id: uuid.UUID, kind: Kind, refs: Collection[str]) -> bool:
    """Whether the computer has not yet answered a command of this kind about one of these."""
    waits = DeviceCommand.device_id == device_id, DeviceCommand.state.in_(("queued", "sent"))
    about = DeviceCommand.kind == str(kind), DeviceCommand.ref.in_(refs)
    return session.scalar(select(DeviceCommand.id).where(*waits, *about).limit(1)) is not None


def sweep(session: Session, now: datetime) -> int:
    """End commands nobody answered in time, and forget old ones. The computer comes first, as everywhere
    (``hold``): it may be disconnected at this moment, which ends its commands too."""
    waits_no_longer = DeviceCommand.state.in_(("queued", "sent")), DeviceCommand.expires_at < now
    ended = 0
    for device_id in sorted(
        session.scalars(select(DeviceCommand.device_id).where(*waits_no_longer).distinct())
    ):
        device = hold_row(session, Device, device_id)
        if device is None:
            continue
        why = reason("device_silent", name=device.label)
        of_it = select(DeviceCommand).where(DeviceCommand.device_id == device_id, *waits_no_longer)
        for row in session.scalars(of_it.order_by(DeviceCommand.id)).all():
            row.state, row.finished_at, row.payload_sealed = "expired", now, ""
            _tell(session, row, CommandResult(id=row.id, ok=False, reason=why))
            ended += 1
    old = select(DeviceCommand.id).where(DeviceCommand.finished_at < now - timedelta(days=1))
    for command_id in session.scalars(old).all():
        found = session.get(DeviceCommand, command_id)
        if found is not None:
            session.delete(found)
    return ended


# ------------------------------------------------------------------ what a computer tells


def greet(session: Session, device_id: uuid.UUID, hello: Hello) -> Device:
    """A runner has connected. Commands a former run of it had taken are over: it cannot finish them."""
    row = session.get(Device, device_id)
    if row is None:
        raise NotFound("这台电脑不存在", code="device_gone")
    restarted = row.session_id is not None and row.session_id != hello.session_id
    renewed = bool(row.version) and row.version != hello.version
    row.session_id, row.version, row.os = hello.session_id, hello.version, hello.os
    row.protocol, row.clock_ahead = hello.protocol, clocks.ahead(hello.clock, utcnow())
    row.addresses = [dict(a) for a in hello.addresses]
    row.last_seen_at = utcnow()
    if restarted:
        taken = session.scalars(
            select(DeviceCommand).where(DeviceCommand.device_id == device_id, DeviceCommand.state == "sent")
        )
        for command in taken.all():
            if command.kind in MUST_HAPPEN:
                command.state = "queued"
                continue
            command.state, command.finished_at, command.payload_sealed = "failed", utcnow(), ""
            why = reason("device_restarted", name=row.label)
            _tell(session, command, CommandResult(id=command.id, ok=False, reason=why))
    happened(session, device_id, Happened(runs=hello.runs))
    for handler in _greetings if row.leaving_at is None else ():
        step_again(session, partial(handler, session, row, hello.runs))
    if renewed and row.leaving_at is None:
        send(session, device_id, Kind.DETECT, {}, None)  # another version may know more about its tools
    return row


def seen(session: Session, device_id: uuid.UUID) -> None:
    session.execute(update(Device).where(Device.id == device_id).values(last_seen_at=utcnow()))


def happened(session: Session, device_id: uuid.UUID, news: Happened) -> None:
    row = session.get(Device, device_id)
    if row is None or row.leaving_at is not None:
        return  # what happens there is nobody's business here any more
    news = clocks.news_in_our_time(news, row.clock_ahead)
    if news.runs:
        for handler in _runs:
            try:
                step_again(session, partial(handler, session, row, news.runs))
            except Exception:
                log.exception("handling the windows of %s failed", device_id)
    for found in reported.events(news.log):
        refs = {**found.refs, "device_id": str(device_id)}
        deliver(found.model_copy(update={"workspace_id": row.workspace_id, "refs": refs}))
