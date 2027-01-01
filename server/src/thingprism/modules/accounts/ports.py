"""What accounts need from modules that come after them: which pool an account is in and who may use it
through one (``pools.service``), and the names of models somebody has typed (``gateway.service``). They fill
this in when they are imported."""

import uuid
from collections.abc import Sequence
from typing import Protocol

from sqlalchemy.orm import Session

from thingprism.modules.workspace.service import WorkspaceContext

from .models import Account
from .schemas import AccountModels


class Pools(Protocol):
    def pool_of(self, session: Session, workspace_id: uuid.UUID) -> dict[uuid.UUID, uuid.UUID]:
        """Account -> its pool."""
        ...

    def check(self, session: Session, workspace_id: uuid.UUID, pool_id: uuid.UUID, provider: str) -> None:
        """Raises unless the pool is there and takes accounts of this provider."""
        ...

    def join(
        self, session: Session, ctx: WorkspaceContext, pool_id: uuid.UUID, account_id: uuid.UUID
    ) -> None:
        """Put the account into a pool (and take it out of another). Raises when it does not fit."""
        ...

    def leave(self, session: Session, ctx: WorkspaceContext, account_id: uuid.UUID) -> None: ...

    def shared_with(self, session: Session, ctx: WorkspaceContext) -> set[uuid.UUID]:
        """Accounts this member may use because a pool was granted to them."""
        ...


class Models(Protocol):
    def known(self, session: Session, account_id: uuid.UUID) -> AccountModels:
        """Whether an API key's service lists its models, and the names somebody has typed."""
        ...

    def typed(self, session: Session, account: Account, before: Sequence[str]) -> list[str]:
        """The names somebody has typed, to take them to another computer. ``before``: what was taken along
        the last time. A name of it that the service itself lists by now was not taken away by anybody."""
        ...

    def type_in(self, session: Session, account: Account, names: list[str]) -> None:
        """These and no others. What the service itself lists stays."""
        ...


_pools: Pools | None = None
_models: Models | None = None


def connect_pools(pools: Pools) -> None:
    global _pools
    _pools = pools


def connect_models(models: Models) -> None:
    global _models
    _models = models


def models() -> Models:
    if _models is None:  # pragma: no cover - the app imports the gateway before it answers anything
        raise RuntimeError("modules.gateway.service has not been imported")
    return _models


def pools() -> Pools:
    if _pools is None:  # pragma: no cover - the app imports pools before it answers anything
        raise RuntimeError("modules.pools.service has not been imported")
    return _pools
