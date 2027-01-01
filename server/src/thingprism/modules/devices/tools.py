"""Managing official CLI programs on a computer: locating them and switching accounts. Installing and
upgrading them takes longer than a request may, see ``packages.py``.

Every action that runs a program or changes a configuration file on a computer goes through
``service.require_own`` so only the person whose computer it is may act on it.
"""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from thingprism.core.errors import AppError
from thingprism.core.redact import hiding
from thingprism.integrations.providers.base import CliApiSwitch
from thingprism.integrations.providers.registry import registry
from thingprism.modules.audit import service as audit
from thingprism.modules.gateway import service as gateway
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import Kind

from . import service
from .models import Device
from .reasons import reason
from .schemas import (
    DeviceOut,
    ToolApplyAccountIn,
    ToolApplyAccountOut,
    ToolApplyGatewayIn,
    ToolPath,
    ToolRevertAccountOut,
)


def candidates(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, provider: str, mode: str
) -> list[str]:
    result = _ask(session, ctx, device_id, {"provider": provider, "mode": mode})
    return [str(path) for path in result.get("candidates") or []]


def choose(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, provider: str, data: ToolPath
) -> DeviceOut:
    if data.path is not None:
        _ask(session, ctx, device_id, {"provider": provider, "mode": data.mode, "path": data.path})
    row = service.require_own(session, ctx, device_id)
    session.refresh(row)
    key = f"{provider}:{data.mode}"
    paths = {name: path for name, path in row.tool_paths.items() if name != key}
    row.tool_paths = paths | ({key: data.path} if data.path is not None else {})
    session.flush()
    service.send(session, device_id, Kind.DETECT, {}, None)
    return service.read(session, ctx, device_id)


def apply_account(
    session: Session,
    ctx: WorkspaceContext,
    device_id: uuid.UUID,
    provider: str,
    data: ToolApplyAccountIn,
) -> ToolApplyAccountOut:
    """Point the user's own copy of a tool at an API key of the workspace."""
    device = service.require_own(session, ctx, device_id)
    tool, switcher = _switcher(provider)
    name, protocol, base_url, api_key = service.resolve_api_target(
        session, ctx, data.account_id, switcher.protocols, tool
    )
    target = {"protocol": protocol, "base_url": base_url, "api_key": api_key, **_small(data.small_model)}
    done = _apply(session, ctx, device, provider, target, name, _model(data.model, tool, switcher))
    gateway.retire_cli_key(session, ctx, tool_name=tool, computer=device.label)
    return done


def apply_gateway(
    session: Session,
    ctx: WorkspaceContext,
    device_id: uuid.UUID,
    provider: str,
    data: ToolApplyGatewayIn,
) -> ToolApplyAccountOut:
    """Point the user's own copy of a tool at the gateway, which chooses among the keys. The computer knows
    the address: where it reaches this server."""
    device = service.require_own(session, ctx, device_id)
    tool, switcher = _switcher(provider)
    model = _model(data.model, tool, switcher)
    protocol = switcher.protocols[0]
    name, api_key, only_there = gateway.provision_cli_key(
        session, ctx, tool_name=tool, computer=device.label, pool_id=data.pool_id
    )
    at = {"path": gateway.path_for(protocol), "only_there": only_there}
    target = {"protocol": protocol, "gateway": at, "api_key": api_key, **_small(data.small_model)}
    return _apply(session, ctx, device, provider, target, name, model, via="gateway")


def _switcher(provider: str) -> tuple[str, CliApiSwitch]:
    found = registry.get(provider)
    if found is None or found.cli is None:
        raise AppError.because(reason("tool_unknown"))
    if found.cli.api_switch is None:
        raise AppError.because(reason("tool_switch_unsupported", tool=found.descriptor.name))
    return found.descriptor.name, found.cli.api_switch


def _model(chosen: str | None, tool: str, switcher: CliApiSwitch) -> str:
    model = (chosen or "").strip()
    if switcher.needs_model and not model:
        raise AppError.because(reason("tool_switch_needs_model", tool=tool))
    return model


def _small(chosen: str | None) -> dict[str, str]:
    """A tool that has no second model passes over it."""
    return {"small_model": chosen.strip()} if chosen and chosen.strip() else {}


def _apply(
    session: Session,
    ctx: WorkspaceContext,
    device: Device,
    provider: str,
    target: dict[str, Any],
    name: str,
    model: str,
    **more: str,
) -> ToolApplyAccountOut:
    device_id, label = device.id, device.label
    with hiding(target["api_key"]):
        payload = {"provider": provider, "model": model, **target}
        result = service.ask(session, device_id, Kind.TOOL_APPLY_ACCOUNT, payload, by=ctx.user.id)
    audit.record(
        session,
        ctx,
        "device.tool_account_applied",
        target_type="device",
        target_id=device_id,
        target_label=label,
        details={"provider": provider, "account": name, "protocol": target["protocol"], **more},
    )
    return ToolApplyAccountOut(
        ok=bool(result.get("ok", True)),
        provider=provider,
        account_name=name,
        protocol=target["protocol"],
        base_url=str(result.get("base_url") or target.get("base_url") or ""),
        config_path=str(result.get("config_path") or ""),
    )


def revert_account(
    session: Session,
    ctx: WorkspaceContext,
    device_id: uuid.UUID,
    provider: str,
) -> ToolRevertAccountOut:
    """Remove ThingPrism-managed gateway overrides so the CLI returns to its official default login."""
    device = service.require_own(session, ctx, device_id)
    found = registry.get(provider)
    if found is None or found.cli is None:
        raise AppError.because(reason("tool_unknown"))
    switcher = found.cli.api_switch
    if switcher is None or switcher.revert is None:
        raise AppError.because(reason("tool_switch_unsupported", tool=found.descriptor.name))
    label = device.label
    result = service.ask(
        session,
        device_id,
        Kind.TOOL_REVERT_ACCOUNT,
        {"provider": provider},
        by=ctx.user.id,
    )
    config_path = str(result["config_path"]) if result.get("config_path") else None
    gateway.retire_cli_key(session, ctx, tool_name=found.descriptor.name, computer=label)
    audit.record(
        session,
        ctx,
        "device.tool_account_reverted",
        target_type="device",
        target_id=device_id,
        target_label=label,
        details={"provider": provider},
    )
    return ToolRevertAccountOut(
        ok=bool(result.get("ok", True)),
        provider=provider,
        config_path=config_path,
    )


def _ask(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, payload: dict[str, Any]
) -> dict[str, Any]:
    service.require_own(session, ctx, device_id)
    return service.ask(session, device_id, Kind.CANDIDATES, payload, by=ctx.user.id)
