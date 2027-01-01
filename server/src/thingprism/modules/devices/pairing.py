"""Connecting somebody's own computer to this server.

The page shows a link; the computer that is given it gets a token and belongs to the person who made the
link. Good once and for ten minutes. Of the code only its fingerprint and the key for the answer are
kept, the key sealed and only until it was used (``runner/joining.py`` says how both sides use them).
"""

import base64
import shlex
import uuid
from datetime import datetime, timedelta
from urllib.parse import urlsplit

from pydantic import BaseModel
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from thingprism import __version__
from thingprism.core import channel
from thingprism.core.crypto import SecretBox, SecretUnreadable
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, NotFound
from thingprism.core.security import new_token, token_digest
from thingprism.modules.audit import service as audit
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner import installed, joining
from thingprism.runner.protocol import Kind

from . import service
from .models import Device, DevicePairing
from .reasons import reason
from .schemas import PairingByHand, PairingFile, PairingOut, PairingState

GOOD_FOR = timedelta(minutes=10)
NEVER_CAME = timedelta(hours=1)
"""A computer that got its token and was not heard of since: the answer was lost on the way."""
CHANNEL = "runner"


# ------------------------------------------------------------------ the page


def begin(
    session: Session, ctx: WorkspaceContext, box: SecretBox, address: str, *, released: bool = False
) -> PairingOut:
    """A new link. The one this person made before it is over: there is one dialog at a time. ``released``:
    there is something to download for this version."""
    session.execute(
        delete(DevicePairing).where(
            DevicePairing.workspace_id == ctx.workspace_id,
            DevicePairing.created_by == ctx.user.id,
            DevicePairing.used_at.is_(None),
        )
    )
    link = joining.JoinLink(address, joining.new_code())
    row = DevicePairing(
        workspace_id=ctx.workspace_id,
        code_digest=joining.name_of(link.code),
        expires_at=utcnow() + GOOD_FOR,
        created_by=ctx.user.id,
    )
    session.add(row)
    session.flush()
    key = base64.b64encode(joining.answer_key(link.code)).decode()
    row.key_sealed = box.seal(key, context=_context(row))
    return PairingOut(
        id=row.id,
        code=joining.written(link.code),
        link=link.page,
        app_link=link.app,
        command=_command(link) if released else None,
        by_hand=_by_hand(link) if released else None,
        expires_at=row.expires_at,
        problem=reason("pairing_only_here", host=link.host) if _only_here(link) else None,
    )


def _command(link: joining.JoinLink) -> str:
    """For a computer without a screen: fetch the program of this very version, so that both sides understand
    each other, and connect. It stays in the history of that terminal; the link is good once."""
    return f"curl -fsSL {installed.script_address(__version__)} | sh -s -- {shlex.quote(link.page)}"


def _by_hand(link: joining.JoinLink) -> PairingByHand:
    files = [PairingFile(name=installed.SCRIPT, address=installed.script_address(__version__))]
    for architecture in installed.ARCHITECTURES:
        files.append(
            PairingFile(
                architecture=architecture,
                name=installed.program_name(__version__, architecture),
                address=installed.program_address(__version__, architecture),
            )
        )
    command = f"THINGPRISM_FROM=. sh {installed.SCRIPT} {shlex.quote(link.page)}"
    return PairingByHand(files=files, command=command)


def _only_here(link: joining.JoinLink) -> bool:
    host = urlsplit(link.server).hostname or ""
    return host in ("localhost", "::1") or host.endswith(".localhost") or host.startswith("127.")


def state(session: Session, ctx: WorkspaceContext, pairing_id: uuid.UUID) -> PairingState:
    row = session.get(DevicePairing, pairing_id)
    if row is None or row.workspace_id != ctx.workspace_id or row.created_by != ctx.user.id:
        return PairingState(state="over")
    if row.used_at is not None:
        return PairingState(state="used", device_id=row.device_id)
    return PairingState(state="waiting" if row.expires_at > utcnow() else "over")


def withdraw(session: Session, ctx: WorkspaceContext, pairing_id: uuid.UUID) -> None:
    session.execute(
        delete(DevicePairing).where(
            DevicePairing.id == pairing_id,
            DevicePairing.workspace_id == ctx.workspace_id,
            DevicePairing.created_by == ctx.user.id,
            DevicePairing.used_at.is_(None),
        )
    )


# ------------------------------------------------------------------ the computer


def look(session: Session, box: SecretBox, data: joining.Join) -> joining.Sealed:
    """Where the link leads, for the question on the computer. It can still be used afterwards."""
    row, ctx = _open(session, data)
    return _sealed(box, row, _about(session, ctx))


def join(session: Session, box: SecretBox, data: joining.JoinAs) -> joining.Sealed:
    row, ctx = _open(session, data)
    used = session.execute(
        update(DevicePairing)
        .where(DevicePairing.id == row.id, DevicePairing.used_at.is_(None))
        .values(used_at=utcnow())
        .returning(DevicePairing.id)
    )
    if used.first() is None:  # another computer was faster, at this very moment
        raise _gone()
    token = new_token()
    device = Device(
        workspace_id=ctx.workspace_id,
        name=data.name,
        os=data.os,
        version=data.version,
        protocol=data.protocol,
        kind="runner",
        owner_id=ctx.user.id,
        access="owner",
        allow_view=True,
        allow_run=True,
        allow_manage=True,
        token_digest=token_digest(token),
    )
    session.add(device)
    session.flush()
    key = base64.b64encode(channel.key_from(token, CHANNEL)).decode()
    device.peer_secret_sealed = box.seal(key, context=service.channel_context(device.id))
    answer = _sealed(box, row, joining.Joined(device_id=device.id, token=token))
    row.device_id, row.key_sealed = device.id, ""
    service.send(session, device.id, Kind.DETECT, {}, None)
    audit.record(
        session,
        ctx,
        "device.paired",
        target_type="device",
        target_id=device.id,
        target_label=device.label,
        details={"os": device.os, "version": device.version},
    )
    return answer


def leave(session: Session, device_id: uuid.UUID) -> None:
    """The computer was told to disconnect, on the computer itself."""
    row = session.get(Device, device_id, with_for_update=True)
    if row is None:
        return
    ctx = workspace.member_context(session, row.workspace_id, row.owner_id)
    audit.record(
        session,
        ctx,
        "device.removed",
        workspace_id=row.workspace_id,
        target_type="device",
        target_id=row.id,
        target_label=row.name,
        details={"on_the_computer": True},
    )
    session.delete(row)


def sweep(session: Session, now: datetime) -> None:
    session.execute(delete(DevicePairing).where(DevicePairing.expires_at < now - timedelta(days=1)))
    lost = select(Device).where(
        Device.kind == "runner",
        Device.token_digest.is_not(None),
        Device.last_seen_at.is_(None),
        Device.created_at < now - NEVER_CAME,
    )
    for row in session.scalars(lost).all():
        session.delete(row)


def _open(session: Session, data: joining.Join) -> tuple[DevicePairing, WorkspaceContext]:
    """The pairing, and the person it belongs to with the rights they have now."""
    if (why := service.other_version(data.protocol)) is not None:
        raise AppError.because(why)
    row = session.scalar(
        select(DevicePairing).where(
            DevicePairing.code_digest == data.pairing,
            DevicePairing.used_at.is_(None),
            DevicePairing.expires_at > utcnow(),
        )
    )
    ctx = workspace.member_context(session, row.workspace_id, row.created_by) if row is not None else None
    if row is None or ctx is None or "instances.use" not in workspace.permissions_of(ctx):
        raise _gone()
    return row, ctx


def _gone() -> NotFound:
    return NotFound.because(reason("join_code_gone"))


def _about(session: Session, ctx: WorkspaceContext) -> joining.About:
    return joining.About(
        workspace=workspace.workspace_name(session, ctx.workspace_id),
        workspace_id=ctx.workspace_id,
        person=ctx.user.display_name or ctx.user.email,
        person_id=ctx.user.id,
        version=__version__,
    )


def _sealed(box: SecretBox, row: DevicePairing, answer: BaseModel) -> joining.Sealed:
    try:
        key = base64.b64decode(box.open(row.key_sealed, context=_context(row)))
    except SecretUnreadable:  # the server's own key has changed since
        raise _gone() from None
    sealed = channel.seal(key, answer.model_dump_json().encode(), about=joining.ANSWER)
    return joining.Sealed(sealed=base64.b64encode(sealed).decode())


def _context(row: DevicePairing) -> str:
    return f"device-pairing:{row.id}"
