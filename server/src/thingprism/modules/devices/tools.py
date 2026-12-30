"""Managing official CLI programs on a computer: locating, installing, upgrading and switching accounts.

Every action that runs a program or changes a configuration file on a computer goes through
``service.require_own`` so only the person whose computer it is may act on it.
"""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from thingprism.core.config import Settings
from thingprism.core.errors import AppError
from thingprism.core.redact import hiding
from thingprism.core.schemas import Reason
from thingprism.integrations.providers.registry import registry
from thingprism.modules.audit import service as audit
from thingprism.modules.gateway import service as gateway
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.protocol import Kind

from . import service
from .reasons import reason
from .schemas import (
    DeviceOut,
    DeviceTool,
    ToolActionOut,
    ToolApplyAccountIn,
    ToolApplyAccountOut,
    ToolApplyGatewayIn,
    ToolPath,
    ToolRevertAccountOut,
)

PACKAGE_SECONDS = 185.0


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


def install(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, provider: str) -> ToolActionOut:
    return _manage_package(session, ctx, device_id, provider, Kind.TOOL_INSTALL, "device.tool_installed")


def upgrade(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, provider: str) -> ToolActionOut:
    return _manage_package(session, ctx, device_id, provider, Kind.TOOL_UPGRADE, "device.tool_upgraded")


def apply_account(
    session: Session,
    ctx: WorkspaceContext,
    device_id: uuid.UUID,
    provider: str,
    data: ToolApplyAccountIn,
) -> ToolApplyAccountOut:
    """Write an API key / custom gateway account directly into the CLI's config on the user's computer."""
    device = service.require_own(session, ctx, device_id)
    found = registry.get(provider)
    if found is None or found.cli is None:
        raise AppError.because(reason("tool_unknown"))
    switcher = found.cli.api_switch
    if switcher is None:
        raise AppError.because(reason("tool_switch_unsupported", tool=found.descriptor.name))
    account_name, protocol, base_url, api_key = service.resolve_api_target(
        session, ctx, data.account_id, switcher.protocols, found.descriptor.name
    )
    model = (data.model or "").strip() or None
    label = device.label
    with hiding(api_key):
        result = service.ask(
            session,
            device_id,
            Kind.TOOL_APPLY_ACCOUNT,
            {
                "provider": provider,
                "protocol": protocol,
                "base_url": base_url,
                "api_key": api_key,
                "model": model,
            },
            by=ctx.user.id,
        )
    config_path = str(result.get("config_path") or "")
    audit.record(
        session,
        ctx,
        "device.tool_account_applied",
        target_type="device",
        target_id=device_id,
        target_label=label,
        details={"provider": provider, "account": account_name, "protocol": protocol},
    )
    return ToolApplyAccountOut(
        ok=bool(result.get("ok", True)),
        provider=provider,
        account_name=account_name,
        protocol=protocol,
        base_url=base_url,
        config_path=config_path,
    )


def apply_gateway(
    session: Session,
    ctx: WorkspaceContext,
    settings: Settings,
    device_id: uuid.UUID,
    provider: str,
    data: ToolApplyGatewayIn,
) -> ToolApplyAccountOut:
    """Connect a local CLI directly to ThingPrism's local gateway (backed by a pool for auto-failover)."""
    device = service.require_own(session, ctx, device_id)
    found = registry.get(provider)
    if found is None or found.cli is None:
        raise AppError.because(reason("tool_unknown"))
    switcher = found.cli.api_switch
    if switcher is None:
        raise AppError.because(reason("tool_switch_unsupported", tool=found.descriptor.name))
    protocol = switcher.protocols[0]
    label = device.label
    app_name, base_url, api_key = gateway.provision_cli_key(
        session,
        ctx,
        settings,
        tool_name=found.descriptor.name,
        pool_id=data.pool_id,
        protocol=protocol,
    )
    model = (data.model or "").strip() or None
    with hiding(api_key):
        result = service.ask(
            session,
            device_id,
            Kind.TOOL_APPLY_ACCOUNT,
            {
                "provider": provider,
                "protocol": protocol,
                "base_url": base_url,
                "api_key": api_key,
                "model": model,
            },
            by=ctx.user.id,
        )
    config_path = str(result.get("config_path") or "")
    audit.record(
        session,
        ctx,
        "device.tool_account_applied",
        target_type="device",
        target_id=device_id,
        target_label=label,
        details={"provider": provider, "account": app_name, "protocol": protocol, "via": "gateway"},
    )
    return ToolApplyAccountOut(
        ok=bool(result.get("ok", True)),
        provider=provider,
        account_name=app_name,
        protocol=protocol,
        base_url=base_url,
        config_path=config_path,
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


def _manage_package(
    session: Session,
    ctx: WorkspaceContext,
    device_id: uuid.UUID,
    provider: str,
    kind: Kind,
    audit_action: str,
) -> ToolActionOut:
    device = service.require_own(session, ctx, device_id)
    label = device.label
    found = registry.get(provider)
    if found is None or found.cli is None:
        raise AppError.because(reason("tool_unknown"))
    result = service.ask(
        session,
        device_id,
        kind,
        {"provider": provider},
        by=ctx.user.id,
        seconds=PACKAGE_SECONDS,
    )
    ok = bool(result.get("ok"))
    raw_tool = result.get("tool")
    tool = DeviceTool.model_validate(raw_tool) if isinstance(raw_tool, dict) else None
    raw_err = result.get("error_reason")
    err = Reason.model_validate(raw_err) if isinstance(raw_err, dict) else None
    if ok:
        audit.record(
            session,
            ctx,
            audit_action,
            target_type="device",
            target_id=device_id,
            target_label=label,
            details={"provider": provider, "version": tool.version if tool else None},
        )
    return ToolActionOut(ok=ok, output=str(result.get("output") or ""), tool=tool, reason=err)


def _ask(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, payload: dict[str, Any]
) -> dict[str, Any]:
    service.require_own(session, ctx, device_id)
    return service.ask(session, device_id, Kind.CANDIDATES, payload, by=ctx.user.id)
