"""The windows of a computer, for its owner at a terminal there (``thingprism open``).

The computer signs in with its own token, which says which computer it is and no more. What may be done is
what its owner may do on the page now: the role they have today, in the workspace it is connected to, and only
with the windows of this one computer. It goes through the same functions as the page.
"""

import uuid

from sqlalchemy.orm import Session

from thingprism.core.errors import Conflict, Forbidden
from thingprism.core.invocation import Via, ViaKind, acting_via
from thingprism.modules.devices.service import Device
from thingprism.modules.identity import service as identity
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import WindowHere, WindowsHere
from thingprism.runner.terminals import OURS

from . import actions, starting, windows
from .models import Instance
from .reasons import reason
from .schemas import InstanceOut


class Here:
    """``devices.service.Windows``."""

    def here(self, session: Session, device_id: uuid.UUID) -> WindowsHere:
        device, ctx = _owner(session, device_id)
        found = [w for w in windows.listing(session, ctx) if w.device_id == device.id and w.mine]
        name = workspace.workspace_name(session, device.workspace_id)
        return WindowsHere(workspace=name, windows=[_shown(session, window) for window in found])

    def open_here(self, session: Session, device_id: uuid.UUID, window_id: uuid.UUID) -> WindowHere:
        device, ctx = _owner(session, device_id)
        row = windows.get(session, ctx, window_id)
        if row.device_id != device.id:  # not even that it is there
            raise windows.InstanceNotFound("这个窗口不存在")
        if row.state in windows.AT_REST:  # otherwise it is open, or on its way
            if row.open_mode != "cli":
                raise Conflict.because(reason("window_no_terminal", name=row.name))
            with acting_via(Via(ViaKind.TERMINAL, device.id, f"终端 · {device.label}")):
                actions.start(session, ctx, window_id, terminal=OURS.id)
        return _shown(session, windows.read(session, ctx, window_id))


def _owner(session: Session, device_id: uuid.UUID) -> tuple[Device, WorkspaceContext]:
    device = session.get(Device, device_id)
    ctx = None
    if device is not None and device.kind == "runner" and device.leaving_at is None:
        ctx = workspace.member_context(session, device.workspace_id, device.owner_id)
    if device is None or ctx is None or not identity.is_active(session, ctx.user.id):
        raise Forbidden.because(reason("computer_without_owner"))
    workspace.require_feature(ctx, Feature.ACCOUNTS)  # as the router of the windows asks for it
    workspace.require(ctx, "instances.use")
    return device, ctx


def _shown(session: Session, window: InstanceOut) -> WindowHere:
    row = session.get(Instance, window.id)
    return WindowHere(
        id=window.id,
        name=window.name,
        tool=starting.tool_name(window.provider),
        state=window.state,
        screen=window.screen,
        run_id=row.run_id if row is not None else None,
        reason=window.state_reason,
    )
