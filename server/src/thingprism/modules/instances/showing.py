"""A window as the interface sees it."""

import uuid
from collections.abc import Collection, Mapping
from datetime import datetime

from thingprism.core.schemas import Reason
from thingprism.modules.devices.service import Device, is_online

from .models import Instance
from .reasons import fix_for, reason
from .schemas import InstanceOut, InstanceState

SETTLED = ("stopped", "failed")


def out(
    row: Instance, devices: Mapping[uuid.UUID, Device], usable: Collection[uuid.UUID], now: datetime
) -> InstanceOut:
    device = devices.get(row.device_id) if row.device_id is not None else None
    state: InstanceState = row.state  # type: ignore[assignment]
    why = Reason.model_validate(row.state_reason) if row.state_reason else None
    if state not in SETTLED and (device is None or not is_online(device, now)):
        # What it does now nobody knows. The stored state stays: it is right again when the computer is back.
        state, why = "unknown", reason("device_offline", name=device.name if device else "?")
    return InstanceOut(
        id=row.id,
        name=row.name,
        provider=row.provider,
        device_id=row.device_id,
        working_dir=row.working_dir,
        open_mode=row.open_mode,  # type: ignore[arg-type]
        space=row.space,  # type: ignore[arg-type]
        copy_from=row.copy_from,
        account_id=row.account_id,
        pool_id=row.pool_id,
        active_account_id=row.active_account_id,
        proxy_id=row.proxy_id,
        args=row.args,
        terminal=row.terminal,
        share=row.share,
        state=state,
        state_reason=why,
        fix=fix_for(why.code) if why is not None else None,
        verified=row.verified,
        conversation_id=row.conversation_id,
        started_at=row.started_at,
        last_used_at=row.last_used_at,
        created_at=row.created_at,
        mine=row.device_id is None or row.device_id in usable,
        trace_id=row.trace_id,
    )
