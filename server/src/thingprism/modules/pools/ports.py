"""The windows that use pools. They come after pools in the order of modules, so ``instances.service``
fills this in when it is imported; the policy decides, the windows move themselves."""

import uuid
from typing import Protocol

from sqlalchemy.orm import Session

from thingprism.core.schemas import Reason

from .schemas import ActiveUse


class Windows(Protocol):
    def active(self, session: Session, workspace_id: uuid.UUID) -> list[ActiveUse]:
        """Windows that are running and not in the middle of a change."""
        ...

    def switch(
        self,
        session: Session,
        workspace_id: uuid.UUID,
        instance_id: uuid.UUID,
        account_id: uuid.UUID,
        reason: Reason,
        automatic: bool,
    ) -> None:
        """Begin moving a window to another account. ``record_switch`` is called when it has moved."""
        ...

    def stop(
        self, session: Session, workspace_id: uuid.UUID, instance_id: uuid.UUID, reason: Reason
    ) -> None: ...


class _NoWindows:
    def active(self, session: Session, workspace_id: uuid.UUID) -> list[ActiveUse]:
        return []

    def switch(
        self,
        session: Session,
        workspace_id: uuid.UUID,
        instance_id: uuid.UUID,
        account_id: uuid.UUID,
        reason: Reason,
        automatic: bool,
    ) -> None:
        raise RuntimeError("no windows are connected")

    def stop(self, session: Session, workspace_id: uuid.UUID, instance_id: uuid.UUID, reason: Reason) -> None:
        raise RuntimeError("no windows are connected")


_windows: Windows = _NoWindows()


def connect_users(windows: Windows) -> None:
    global _windows
    _windows = windows


def windows() -> Windows:
    return _windows
