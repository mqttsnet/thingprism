"""The environments of accounts: what was chosen for their pages, and where those have been opened.

It knows accounts by their identity id only and imports nothing of them, so that the accounts module can
ask here for time zone and language. Whoever has a member's request in hand asks the accounts module
first whether that member may see the account.
"""

import contextlib
import uuid
from collections.abc import Callable, Mapping
from typing import Any

from pydantic import ValidationError
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from thingprism.core.db import utcnow
from thingprism.core.errors import AppError
from thingprism.integrations.environment import EnvironmentSettings
from thingprism.modules.proxies import service as proxies
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.environments import Seen

from .models import AccountEnvironment, EnvironmentPlace

PORTABLE_VERSION = 1
REGION = frozenset({"timezone", "locale"})
FIELDS = tuple(EnvironmentSettings.model_fields)

ChangeListener = Callable[[Session, uuid.UUID, uuid.UUID], None]
_listeners: list[ChangeListener] = []


def on_region_changed(listener: ChangeListener) -> ChangeListener:
    """``listener(session, workspace_id, identity_id)`` when an account's time zone or language was set
    to something else: the vendor will see the difference, so the account remembers it."""
    _listeners.append(listener)
    return listener


# ---------------------------------------------------------------- what was chosen


def settings_of(session: Session, identity_id: uuid.UUID) -> EnvironmentSettings:
    return _settings(session.get(AccountEnvironment, identity_id))


def settings_in(session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, EnvironmentSettings]:
    """Of every account of the workspace that has any; the others have the defaults."""
    rows = session.scalars(select(AccountEnvironment).where(AccountEnvironment.workspace_id == workspace_id))
    return {row.identity_id: _settings(row) for row in rows}


def _settings(row: AccountEnvironment | None) -> EnvironmentSettings:
    if row is None:
        return EnvironmentSettings()
    return EnvironmentSettings.model_validate({name: getattr(row, name) for name in FIELDS})


def change(
    session: Session, workspace_id: uuid.UUID, identity_id: uuid.UUID, values: Mapping[str, Any]
) -> set[str]:
    """Set what is given and leave the rest. Returns the names of what is different now."""
    before = settings_of(session, identity_id)
    after = before.model_copy(update=_checked(before, values))
    return _save(session, workspace_id, identity_id, before, after)


def _checked(before: EnvironmentSettings, values: Mapping[str, Any]) -> dict[str, Any]:
    """The given values as our own model reads them; a wrong one is refused as a whole."""
    whole = {**before.model_dump(mode="json"), **values}
    try:
        after = EnvironmentSettings.model_validate(whole)
    except ValidationError as exc:
        details = [{"loc": list(e["loc"]), "msg": e["msg"]} for e in exc.errors()]
        raise AppError("环境的设置不正确", code="environment_invalid", details=details) from None
    return {name: getattr(after, name) for name in values if name in FIELDS}


def _save(
    session: Session,
    workspace_id: uuid.UUID,
    identity_id: uuid.UUID,
    before: EnvironmentSettings,
    after: EnvironmentSettings,
) -> set[str]:
    changed = {name for name in FIELDS if getattr(before, name) != getattr(after, name)}
    if not changed:
        return changed
    row = session.get(AccountEnvironment, identity_id)
    if row is None:
        row = AccountEnvironment(identity_id=identity_id, workspace_id=workspace_id)
        session.add(row)
    for name, value in after.model_dump(mode="json").items():
        setattr(row, name, value)
    row.updated_at = utcnow()
    session.flush()
    if changed & REGION:
        for listener in _listeners:
            listener(session, workspace_id, identity_id)
    return changed


def region(
    session: Session, identity_id: uuid.UUID, proxy_id: uuid.UUID | None
) -> tuple[str | None, str | None]:
    """Time zone and language of the account's own windows; ``None``: as the computer."""
    chosen = settings_of(session, identity_id)
    exit_zone, exit_locale = proxies.region(session, proxy_id) if proxy_id is not None else (None, None)

    def pick(wanted: str | None, automatic: str | None) -> str | None:
        return automatic if wanted is None else None if wanted == "device" else wanted

    return pick(chosen.timezone, exit_zone), pick(chosen.locale, exit_locale)


# ---------------------------------------------------------------- moving to another computer


def portable(session: Session, workspace_id: uuid.UUID, identity_id: uuid.UUID) -> dict[str, Any]:
    """The settings as plain JSON for the file accounts travel in: no secret, no id. What the pages have
    stored stays on the computer; it is sealed for it."""
    row = session.get(AccountEnvironment, identity_id)
    mine = row if row is not None and row.workspace_id == workspace_id else None
    return {"version": PORTABLE_VERSION, **_settings(mine).model_dump(mode="json")}


def restore(session: Session, ctx: WorkspaceContext, identity_id: uuid.UUID, data: Mapping[str, Any]) -> None:
    """Take over settings from a file. It may come from anywhere: names we do not know are ignored, and
    what is missing or makes no sense gets its default, which is the safe side."""
    before, after = settings_of(session, identity_id), EnvironmentSettings()
    for name in FIELDS:
        if name in data:
            with contextlib.suppress(AppError):
                after = after.model_copy(update=_checked(after, {name: data[name]}))
    _save(session, ctx.workspace_id, identity_id, before, after)


def seen(
    session: Session, workspace_id: uuid.UUID, device_id: uuid.UUID | None, identity_id: uuid.UUID | None
) -> dict[str, Any]:
    """What the last check read on this computer, for the comparison before an import: exit, region,
    browser and hardware. ``None`` where it is not known. Without an identity: the computer itself."""
    row = place(session, workspace_id, device_id, identity_id) if device_id is not None else None
    found = Seen.model_validate(row.seen).model_dump(mode="json") if row is not None and row.seen else {}
    names = ("exit_ip", "timezone", "locale", "system", "browser", "webgl_renderer", "webgl_hash",
             "canvas_hash", "at")  # fmt: skip
    return {name: found.get(name) for name in names}


def place(
    session: Session, workspace_id: uuid.UUID, device_id: uuid.UUID, identity_id: uuid.UUID | None
) -> EnvironmentPlace | None:
    """The environment on one computer, or ``None`` when nothing has happened there yet."""
    return session.scalar(
        select(EnvironmentPlace).where(
            EnvironmentPlace.workspace_id == workspace_id,
            EnvironmentPlace.device_id == device_id,
            EnvironmentPlace.identity_id.is_(None)
            if identity_id is None
            else EnvironmentPlace.identity_id == identity_id,
        )
    )


# ---------------------------------------------------------------- the end


def forget(session: Session, identity_id: uuid.UUID) -> None:
    """The account is gone: what was chosen and noted for it goes too."""
    session.execute(delete(AccountEnvironment).where(AccountEnvironment.identity_id == identity_id))
    session.execute(delete(EnvironmentPlace).where(EnvironmentPlace.identity_id == identity_id))
