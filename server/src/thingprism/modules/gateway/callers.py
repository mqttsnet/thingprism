"""Who asks the gateway, and what it is told when it may not."""

import uuid
from dataclasses import dataclass

from thingprism.core.schemas import Reason

from .schemas import GatewayClientOrigin


@dataclass(frozen=True, slots=True)
class Caller:
    """An application that has shown its key. Holds no key and no database row."""

    app_id: uuid.UUID
    workspace_id: uuid.UUID
    name: str
    icon: str
    pool_id: uuid.UUID | None
    models: tuple[str, ...] | None
    mcp: bool
    user_id: uuid.UUID | None
    """Who has connected it."""
    by_admin: bool = True
    rpm_limit: int | None = None
    """Optional per-app requests-per-minute cap."""
    client_ip: str | None = None
    client_scope: GatewayClientOrigin | None = None
    window_id: uuid.UUID | None = None
    """It is a window of a tool. Then that is what people see at work, and not an application."""

    @property
    def source_id(self) -> uuid.UUID:
        """Who it is for open pages (``modules.activity``)."""
        return self.window_id or self.app_id


class Refused(Exception):
    """The application may not in; ``status`` is for the HTTP answer."""

    def __init__(self, why: Reason, status: int, retry_after: int | None = None) -> None:
        super().__init__(why.code)
        self.reason = why
        self.status = status
        self.retry_after = retry_after
