"""What is known about the tools of a computer: which are being installed (``packages.py`` does it), which are
behind the newest version (``newest.py`` asks for that), and those people added by a command, as providers.
``custom.py`` is where they are added.

The registry holds them while the server runs, so that all code asks for a provider in one way. A
computer has no database: it gets its own tools along with every command (``service.send``).
"""

import uuid
from collections import defaultdict
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.integrations.providers.base import System
from thingprism.integrations.providers.common.custom_tool import CustomTool, build
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.web.releases import is_newer
from thingprism.runner.protocol import PACKAGE_SECONDS

from .models import Device, DeviceCustomTool, DevicePackage, NewestTool
from .schemas import ToolPackage

TOLD_FOR = timedelta(days=1)
"""How long the page says how an installation ended."""
LONGEST = timedelta(seconds=PACKAGE_SECONDS + 60)
"""An installation takes no longer: by then the computer has given up and said so, or is given up."""


def system_of(device: Device) -> System:
    name = device.os.lower()
    if name.startswith("windows"):
        return "windows"
    return "macos" if name.startswith(("mac", "darwin")) else "linux"


def described(row: DeviceCustomTool) -> CustomTool:
    return CustomTool(id=row.id, name=row.name, command=row.command, home_variable=row.home_variable)


def rows_of(session: Session, device_id: uuid.UUID) -> list[DeviceCustomTool]:
    query = select(DeviceCustomTool).where(DeviceCustomTool.device_id == device_id)
    return list(session.scalars(query.order_by(DeviceCustomTool.created_at)))


def custom_tools(session: Session, device_id: uuid.UUID) -> list[CustomTool]:
    return [described(row) for row in rows_of(session, device_id)]


def goes_on(row: DevicePackage, now: datetime) -> bool:
    return row.state == "running" and now - row.started_at < LONGEST + timedelta(minutes=1)


def package_out(row: DevicePackage) -> ToolPackage:
    return ToolPackage.model_validate(row, from_attributes=True)


def packages(session: Session, workspace_id: uuid.UUID, now: datetime) -> dict[uuid.UUID, list[ToolPackage]]:
    """By computer: what is being installed there or was a short while ago."""
    found: dict[uuid.UUID, list[ToolPackage]] = defaultdict(list)
    query = select(DevicePackage).where(DevicePackage.workspace_id == workspace_id)
    for row in session.scalars(query.order_by(DevicePackage.started_at)):
        if goes_on(row, now) or (row.ended_at is not None and now - row.ended_at < TOLD_FOR):
            found[row.device_id].append(package_out(row))
    return found


def newest_versions(session: Session) -> dict[str, str]:
    rows = session.execute(select(NewestTool.provider, NewestTool.version))
    return {provider: version for provider, version in rows if version is not None}


def newer_than(tool: Mapping[str, Any], newest: Mapping[str, str]) -> str | None:
    """The newest version of a tool that a computer has found, if that is newer than its own. Nothing is said
    where the two cannot be compared, nor of the desktop apps: those have versions of their own, and so has
    what came inside them."""
    there, here = newest.get(str(tool.get("provider"))), tool.get("version")
    if tool.get("mode") != "cli" or tool.get("installed_by") == "app" or there is None or not here:
        return None
    return there if is_newer(there, str(here)) else None


def learn(row: DeviceCustomTool, device: Device) -> None:
    registry.add_custom(build(described(row), system_of(device)))


def learn_custom_tools(session: Session) -> None:
    """Once at start: from then on ``registry.get`` knows them like the built-in ones."""
    query = select(DeviceCustomTool, Device).join(Device, Device.id == DeviceCustomTool.device_id)
    for row, device in session.execute(query):
        learn(row, device)
