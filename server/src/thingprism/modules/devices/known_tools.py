"""The tools people added by a command, as providers. ``custom.py`` is where they are added.

The registry holds them while the server runs, so that all code asks for a provider in one way. A
computer has no database: it gets its own tools along with every command (``service.send``).
"""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.integrations.providers.base import System
from thingprism.integrations.providers.common.custom_tool import CustomTool, build
from thingprism.integrations.providers.registry import registry

from .models import Device, DeviceCustomTool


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


def learn(row: DeviceCustomTool, device: Device) -> None:
    registry.add_custom(build(described(row), system_of(device)))


def learn_custom_tools(session: Session) -> None:
    """Once at start: from then on ``registry.get`` knows them like the built-in ones."""
    query = select(DeviceCustomTool, Device).join(Device, Device.id == DeviceCustomTool.device_id)
    for row, device in session.execute(query):
        learn(row, device)
