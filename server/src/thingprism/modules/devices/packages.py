"""Installing and upgrading official tools on a computer.

It takes minutes, and a request may not: a proxy in front of the server cuts it off after one. So it is begun
here and followed on the page of the computers. There is one row per tool, which says what goes on and how it
ended. The computer answers like to every command; when it is restarted or never answers, the command ends
with a reason (``service.greet``, ``service.sweep``), and so does this.

npm also ends well when it put the same version there again: a mirror may be behind, npm may be set to wait
for some days, or the version was withdrawn. So an upgrade is judged by the version that is there afterwards.
It failed when the page offered a newer one and it is no newer than before. With nothing to offer it is done,
and ``reason`` says which version it is, which may be an older one: whoever had a preview gets the release.
"""

import uuid
from typing import Any

from pydantic import ValidationError
from sqlalchemy.orm import Session

from thingprism.core.db import get_or_add, hold_row, utcnow
from thingprism.core.errors import AppError, Conflict
from thingprism.core.schemas import Reason
from thingprism.core.trace import event, trace
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.web.releases import is_newer
from thingprism.modules.audit import service as audit
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import Kind

from . import service
from .known_tools import goes_on, newer_than, newest_versions, package_out, system_of
from .models import Device, DevicePackage
from .reasons import reason
from .schemas import PackageAction, ToolPackage

KINDS: dict[PackageAction, Kind] = {"install": Kind.TOOL_INSTALL, "upgrade": Kind.TOOL_UPGRADE}
OTHERS = ("app", "other")
RECORDED = {"install": "device.tool_installed", "upgrade": "device.tool_upgraded"}


def start(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, provider: str, action: PackageAction
) -> ToolPackage:
    """Have the computer do it, unless it is at it already: then that is the answer."""
    device = service.require_own(session, ctx, device_id)
    found = registry.get(provider)
    if found is None or found.cli is None:
        raise AppError.because(reason("tool_unknown"))
    if action == "upgrade" and _came_another_way(device, provider):
        raise Conflict.because(reason("tool_upgrade_another_way", **_with(device, provider)))
    service.require_online(session, device_id)
    service.hold(session, device_id)
    key, now = (device_id, provider), utcnow()
    first = {"workspace_id": device.workspace_id, "action": action, "state": "failed", "started_at": now}
    get_or_add(session, DevicePackage, key, **first)
    row = hold_row(session, DevicePackage, key)  # of two at the same moment the second finds it going on
    if row is None:
        raise AppError.because(reason("changed_meanwhile"))
    if goes_on(row, now):
        return package_out(row)
    said = _named(row.provider, action)
    refs = {"device_id": device_id}
    with trace(
        said.code, said.text, params=said.params, workspace_id=row.workspace_id, refs=refs, lasting=True
    ) as t:
        row.action, row.state, row.trace_id = action, "running", t.id
        row.started_by, row.started_at, row.ended_at = ctx.user.id, now, None
        row.reason, row.output = None, ""
        row.version = _version_of(_cli(device, provider)) if action == "upgrade" else None
        service.send(session, device_id, KINDS[action], {"provider": provider}, provider, by=ctx.user.id)
    session.flush()
    return package_out(row)


def _came_another_way(device: Device, provider: str) -> bool:
    """As far as the computer has said. It looks once more by itself (``runner/host.py``)."""
    return _cli(device, provider).get("installed_by") in OTHERS


def _cli(device: Device, provider: str) -> dict[str, Any]:
    found = (t for t in device.tools if t.get("provider") == provider and t.get("mode") == "cli")
    return next(found, {})


def _version_of(tool: Any) -> str | None:
    return str(tool.get("version") or "")[:80] or None if isinstance(tool, dict) else None


def _with(device: Device, provider: str) -> dict[str, str]:
    """The tool, and the program that upgrades it there."""
    found = registry.get(provider)
    argv = found.cli.upgrade.get(system_of(device)) if found is not None and found.cli is not None else None
    return {"tool": found.descriptor.name if found is not None else provider, "command": (argv or ("",))[0]}


def _named(provider: str, action: str) -> Reason:
    found = registry.get(provider)
    return reason(f"device.tool_{action}", tool=found.descriptor.name if found is not None else provider)


@service.on_result(Kind.TOOL_INSTALL)
@service.on_result(Kind.TOOL_UPGRADE)
def _ended(session: Session, device: Device, ref: str | None, result: dict[str, Any]) -> None:
    row = hold_row(session, DevicePackage, (device.id, ref)) if ref else None
    if row is None or row.state != "running":
        return
    before, version = row.version, _version_of(result.get("tool"))
    why = None if result.get("ok") is True else _why(result)
    note = None
    if why is None and row.action == "upgrade" and before and version:
        about = _with(device, row.provider) | {"version": version}
        newest = newer_than(result["tool"], newest_versions(session))
        if newest is not None and not is_newer(version, before):
            why = reason("tool_upgrade_not_there", newest=newest, **about)
        elif version == before or is_newer(before, version):
            note = reason("tool_upgrade_nothing_newer", **about)
    row.state, row.ended_at, row.reason = "failed" if why else "done", utcnow(), why or note
    row.output, row.version = str(result.get("output") or "")[-4000:], version
    said = _named(row.provider, row.action)
    event(
        said.code, said.text, params=said.params, reason=why, area="device",
        level="error" if why else "info", state="failed" if why else "ok",
        workspace_id=row.workspace_id, refs={"device_id": device.id}, trace_id=row.trace_id,
    )  # fmt: skip
    if why is None:
        audit.record(
            session,
            workspace.member_context(session, row.workspace_id, row.started_by),
            RECORDED[row.action],
            workspace_id=row.workspace_id,
            target_type="device",
            target_id=device.id,
            target_label=device.label,
            details={"provider": row.provider, "version": row.version},
        )


def _why(result: dict[str, Any]) -> Reason:
    """In the words of the computer, or of the server when it never answered."""
    try:
        return Reason.model_validate(result.get("reason") or result.get("error_reason"))
    except ValidationError:
        return reason("computer_error")
