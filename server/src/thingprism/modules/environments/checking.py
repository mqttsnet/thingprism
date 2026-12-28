"""Looking at an environment: asked for here, done on the computer, compared with what was set."""

import uuid
from typing import Any

from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.db import utcnow
from thingprism.core.errors import Conflict
from thingprism.core.reasons import reason
from thingprism.core.schemas import Reason
from thingprism.core.trace import trace
from thingprism.integrations.environment import EnvironmentSettings
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.proxies import service as proxies
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.environments import Check, Seen

from . import choosing, opening, places
from .models import EnvironmentPlace
from .opening import Owner
from .schemas import CheckItem, EnvironmentCheck, EnvironmentOut


def start(
    session: Session, ctx: WorkspaceContext, box: SecretBox, owner: Owner, device: Device, exit_url: str
) -> None:
    """The proxy may be down or somewhere else: that is what a check is for. It never goes out without."""
    if (taken := opening.withheld(session, owner)) is not None:
        raise Conflict.because(taken)
    place = places.noted(session, owner.workspace_id, device.id, owner.identity_id)
    timezone, locale = choosing.region(session, owner.identity_id, owner.proxy_id)
    spec = Check(
        identity_id=owner.identity_id,
        provider=owner.provider,
        settings=choosing.settings_of(session, owner.identity_id),
        timezone=timezone,
        locale=locale,
        proxy=opening.way_out(session, box, owner.proxy_id),
        exit_url=exit_url,
    )
    _send(session, ctx, place, spec)


def start_for_computer(session: Session, ctx: WorkspaceContext, device: Device) -> None:
    """The computer itself, without any account: what is compared before an import."""
    place = places.noted(session, ctx.workspace_id, device.id, None)
    _send(session, ctx, place, Check(identity_id=place.id, provider="none"))


def _send(session: Session, ctx: WorkspaceContext, place: EnvironmentPlace, spec: Check) -> None:
    with trace("environment.check", "检查环境", area="web", workspace_id=ctx.workspace_id, lasting=True):
        place.check_state, place.check_reason = "running", None
        devices.send(
            session,
            place.device_id,
            "page_check",
            spec.model_dump(mode="json"),
            str(place.id),
            by=ctx.user.id,
        )


@devices.on_result("page_check")
def _seen(session: Session, _device: Any, ref: str | None, result: dict[str, Any]) -> None:
    place = session.get(EnvironmentPlace, uuid.UUID(ref)) if ref else None
    if place is None:
        return
    place.checked_at = utcnow()
    if result.get("seen"):
        place.seen = Seen.model_validate(result["seen"]).model_dump(mode="json")
        place.check_state, place.check_reason = "done", None
    else:
        why = result.get("reason")
        place.check_state = "failed"
        place.check_reason = Reason.model_validate(why) if why else reason("check_failed")


# ---------------------------------------------------------------- what the page shows


def out(session: Session, owner: Owner, device: Device | None, *, native: bool = False) -> EnvironmentOut:
    settings = choosing.settings_of(session, owner.identity_id)
    region = choosing.region(session, owner.identity_id, owner.proxy_id)
    place = places.place(session, owner.workspace_id, device.id, owner.identity_id) if device else None
    engine = opening.engine_for(session, owner, device, native=native) if device else None
    return EnvironmentOut(
        **settings.model_dump(),
        used_timezone=region[0],
        used_locale=region[1],
        used_engine=engine,
        applies=opening.applies_on(engine, device),
        device_id=device.id if device else None,
        opened_at=place.opened_at if place else None,
        blocked=opening.blocked(session, owner, settings, place),
        check=_check(session, owner, settings, region, place),
    )


def _check(
    session: Session,
    owner: Owner,
    settings: EnvironmentSettings,
    region: tuple[str | None, str | None],
    place: EnvironmentPlace | None,
) -> EnvironmentCheck | None:
    if place is None or not place.check_state:
        return None
    seen = Seen.model_validate(place.seen) if place.seen else None
    return EnvironmentCheck(
        state=place.check_state,  # type: ignore[arg-type]
        reason=place.check_reason,
        seen=seen,
        differs=_differs(session, owner, settings, region, seen) if seen else [],
        checked_at=place.checked_at,
    )


def _differs(
    session: Session,
    owner: Owner,
    settings: EnvironmentSettings,
    region: tuple[str | None, str | None],
    seen: Seen,
) -> list[CheckItem]:
    """What could not be read is not called different."""
    exit_ip = proxies.exit_ip(session, owner.proxy_id) if owner.proxy_id is not None else None
    found: list[CheckItem] = []
    if exit_ip and seen.exit_ip and exit_ip != seen.exit_ip:
        found.append("exit_ip")
    if region[0] and seen.timezone and region[0] != seen.timezone:
        found.append("timezone")
    if region[1] and seen.locale and region[1] != seen.locale:
        found.append("locale")
    if region[1] and seen.dates and region[1].split("-")[0] != seen.dates.split("-")[0]:
        found.append("dates")
    if owner.proxy_id is not None and settings.webrtc_proxy_only and seen.webrtc is False:
        found.append("webrtc")
    return found
