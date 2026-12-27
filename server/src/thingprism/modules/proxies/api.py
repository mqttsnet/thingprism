import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, status

from thingprism.core.crypto import SecretBox
from thingprism.core.db import DB, utcnow
from thingprism.core.errors import ERROR_RESPONSES
from thingprism.integrations.ip_quality import DEFAULT, SOURCES, page_url
from thingprism.integrations.proxies.local import find_local
from thingprism.modules.devices import service as devices
from thingprism.modules.workspace.schemas import Feature
from thingprism.modules.workspace.service import WorkspaceContext, require_permission, requires_feature

from . import checks, expiring, service, showing
from .reasons import reason
from .schemas import (
    LocalProxyOut,
    ProxyCheckIn,
    ProxyDistributed,
    ProxyImport,
    ProxyImportResult,
    ProxyIn,
    ProxyOut,
    ProxyQuality,
    ProxySettingsIO,
    ProxyUpdate,
    QualitySourceOut,
)
from .worker import ProxyMonitor

router = APIRouter(
    prefix="/api/workspaces/{workspace_id}",
    tags=["proxies"],
    responses=ERROR_RESPONSES,
    dependencies=[Depends(requires_feature(Feature.ACCOUNTS))],
)
Reader = Annotated[WorkspaceContext, Depends(require_permission("proxies.read"))]
Manager = Annotated[WorkspaceContext, Depends(require_permission("proxies.manage"))]

FIRST_CHECK_SECONDS = 8.0
"""How long adding or changing a proxy waits for its check; after that the page asks again."""


def _box(request: Request) -> SecretBox:
    return request.app.state.secret_box


def _monitor(request: Request) -> ProxyMonitor:
    return request.app.state.proxy_monitor


Box = Annotated[SecretBox, Depends(_box)]
Monitor = Annotated[ProxyMonitor, Depends(_monitor)]


@router.get("/proxies", operation_id="listProxies")
def list_proxies(ctx: Reader, session: DB) -> list[ProxyOut]:
    return service.list_proxies(session, ctx)


@router.post("/proxies", status_code=status.HTTP_201_CREATED, operation_id="createProxy")
def create_proxy(data: ProxyIn, ctx: Manager, session: DB, box: Box, monitor: Monitor) -> ProxyOut:
    """Add a proxy and check it. When the check takes longer than a few seconds the state is still
    ``unknown`` in the answer."""
    row = service.create(session, ctx, data, box)
    session.commit()  # the check reads it in a transaction of its own
    monitor.check([row.id], seconds=FIRST_CHECK_SECONDS)
    session.refresh(row)
    return service.read(session, ctx, row.id)


@router.post("/proxies/import", operation_id="importProxies")
def import_proxies(
    data: ProxyImport, ctx: Manager, session: DB, box: Box, monitor: Monitor
) -> ProxyImportResult:
    """One proxy per line, in any usual form. They are checked in the background."""
    added, failed = service.add_many(session, ctx, data, box)
    session.commit()
    monitor.check([row.id for row in added])
    return ProxyImportResult(added=service.show(session, ctx.workspace_id, added), failed=failed)


@router.post("/proxies/check", status_code=status.HTTP_202_ACCEPTED, operation_id="checkProxies")
def check_proxies(data: ProxyCheckIn, ctx: Manager, session: DB, monitor: Monitor) -> list[ProxyOut]:
    """Check these, or all. A single one is waited for."""
    known = {proxy.id for proxy in service.list_proxies(session, ctx)}
    wanted = known if data.ids is None else known & set(data.ids)
    session.commit()
    monitor.check(wanted, seconds=FIRST_CHECK_SECONDS if len(wanted) == 1 else 0)
    session.expire_all()
    return [proxy for proxy in service.list_proxies(session, ctx) if proxy.id in wanted]


@router.post("/proxies/distribute", operation_id="distributeProxies")
def distribute_proxies(ctx: Manager, session: DB) -> ProxyDistributed:
    """Give every account without a proxy the one that has the fewest accounts."""
    return ProxyDistributed(accounts=service.distribute(session, ctx))


@router.get("/proxies/local", operation_id="findLocalProxies")
def find_local_proxies(ctx: Manager, session: DB) -> list[LocalProxyOut]:
    """Proxy programs that run on this computer. Empty when the server runs somewhere else."""
    if devices.local(session, ctx.workspace_id) is None:
        return []
    known = {(proxy.host, proxy.port) for proxy in service.list_proxies(session, ctx)}
    session.commit()
    return [
        LocalProxyOut(
            kind=found.kind,
            host=found.host,
            port=found.port,
            program=found.program,
            is_system=found.is_system,
            added=(found.host, found.port) in known,
        )
        for found in find_local()
    ]


@router.get("/proxies/quality-sources", operation_id="listQualitySources")
def list_quality_sources(_: Reader) -> list[QualitySourceOut]:
    return [
        QualitySourceOut(
            id=source.id,
            name=source.name,
            description=source.description,
            automatic=source.automatic,
            is_default=source.id == DEFAULT,
            page_url=source.page,
        )
        for source in SOURCES.values()
    ]


@router.get("/proxies/{proxy_id}", operation_id="getProxy")
def get_proxy(proxy_id: uuid.UUID, ctx: Reader, session: DB) -> ProxyOut:
    return service.read(session, ctx, proxy_id)


@router.patch("/proxies/{proxy_id}", operation_id="updateProxy")
def update_proxy(
    proxy_id: uuid.UUID, data: ProxyUpdate, ctx: Manager, session: DB, box: Box, monitor: Monitor
) -> ProxyOut:
    """Only the fields that are sent change. A new address is checked at once."""
    if service.update(session, ctx, proxy_id, data, box):
        session.commit()
        monitor.check([proxy_id], seconds=FIRST_CHECK_SECONDS)
        session.expire_all()
    if "expires_on" in data.model_fields_set:
        expiring.tell(session, utcnow(), proxy_id)
    return service.read(session, ctx, proxy_id)


@router.delete("/proxies/{proxy_id}", status_code=status.HTTP_204_NO_CONTENT, operation_id="deleteProxy")
def delete_proxy(
    proxy_id: uuid.UUID,
    ctx: Manager,
    session: DB,
    move_to: Annotated[str | None, Query(max_length=36)] = None,
) -> None:
    """``move_to``: what the accounts that use it get instead: another proxy's id, ``direct`` or
    ``pause``. Without it a proxy in use is not deleted (409 ``proxy_in_use``)."""
    service.delete(session, ctx, proxy_id, move_to)


@router.post("/proxies/{proxy_id}/accept-exit", operation_id="acceptProxyExit")
def accept_exit(proxy_id: uuid.UUID, ctx: Manager, session: DB) -> ProxyOut:
    """Go on with the new country."""
    service.accept_exit(session, ctx, proxy_id)
    return service.read(session, ctx, proxy_id)


@router.get("/proxies/{proxy_id}/quality", operation_id="compareProxyQuality")
def compare_quality(proxy_id: uuid.UUID, ctx: Manager, session: DB, monitor: Monitor) -> list[ProxyQuality]:
    """What every website says about the exit. Each is asked at most once a day."""
    ip = service.get(session, ctx.workspace_id, proxy_id).exit_ip
    if ip is None:
        why = reason("quality_no_exit")
        return [ProxyQuality(source=s.id, url=page_url(s, ""), reason=why) for s in SOURCES.values()]
    now = utcnow()
    wanted = [s.id for s in SOURCES.values() if s.automatic and checks.may_ask(session, ip, s.id, now)]
    session.commit()
    for source_id in wanted:
        answer = checks.look_up_quality(ip, source_id, monitor.transport)
        checks.record_quality(session, ip, source_id, answer)
        session.commit()
    known = showing.known_quality(session, {ip})
    out = []
    for source in SOURCES.values():
        row = known.get((ip, source.id))
        if row is not None:
            out.append(showing.from_row(row))
        else:
            why = None if source.automatic else reason("quality_no_api")
            out.append(ProxyQuality(source=source.id, url=page_url(source, ip), reason=why))
    return out


@router.get("/proxy-settings", operation_id="getProxySettings")
def get_settings(ctx: Reader, session: DB) -> ProxySettingsIO:
    return service.settings_of(session, ctx.workspace_id)


@router.put("/proxy-settings", operation_id="saveProxySettings")
def save_settings(data: ProxySettingsIO, ctx: Manager, session: DB) -> ProxySettingsIO:
    return service.save_settings(session, ctx, data)
