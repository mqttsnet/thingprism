"""What this computer remembers between two looks at its list."""

import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.integrations.sync.book import Book, Record, Unsent
from thingprism.integrations.sync.stamps import Clock
from thingprism.modules.workspace.service import WorkspaceContext


class Kept(BaseModel):
    """Sealed in the database: the book holds passwords of proxies, and API keys when those are synced."""

    model_config = ConfigDict(hide_input_in_errors=True)

    book: Book
    clock: str = ""
    """The latest stamp this computer has given or seen."""
    number: int = 0
    """Of the last box that was fetched or written. 0: none yet."""
    here: dict[uuid.UUID, uuid.UUID] = Field(default_factory=dict)
    """Record -> what it is in this list."""
    seen: dict[uuid.UUID, dict[str, Any]] = Field(default_factory=dict, repr=False)
    """Record -> how it was in this list at the last look. Only what is different now was changed here; what
    could not be taken over from the book is no change somebody made."""
    unsent: list[tuple[uuid.UUID, str, str]] = Field(default_factory=list)
    refused: dict[uuid.UUID, dict[str, str]] = Field(default_factory=dict)
    """Record -> field -> the stamp of the value that could not be taken over. It is tried again when there
    is another one."""
    held: dict[uuid.UUID, str] = Field(default_factory=dict)
    """Accounts and logins that were deleted on another computer and are still here until somebody has
    decided, with the stamp of the deletion."""
    asking: dict[uuid.UUID, str] = Field(default_factory=dict)
    """Accounts that were deleted here, so many at once that the others are not told before somebody has
    said that it was meant so. With the stamp of when that was noticed."""


@dataclass(slots=True)
class Round:
    """One look at the list, in one transaction."""

    session: Session
    ctx: WorkspaceContext
    box: SecretBox
    computer: uuid.UUID
    """The number this computer writes under."""
    kept: Kept
    clock: Clock
    unsent: Unsent
    secrets: bool = False
    """API keys and secrets of one-time codes go along. As the book says since it was last read."""
    new_proxies: list[uuid.UUID] = field(default_factory=list)
    """To be checked once this is committed."""
    changed: int = 0
    """How many things of this list were changed by what another computer did."""

    @classmethod
    def begin(
        cls, session: Session, ctx: WorkspaceContext, box: SecretBox, computer: uuid.UUID, kept: Kept
    ) -> "Round":
        unsent = {(record, name): before for record, name, before in kept.unsent}
        round = cls(session, ctx, box, computer, kept, Clock(computer, kept.clock), unsent)
        round.read_settings()
        return round

    @property
    def book(self) -> Book:
        return self.kept.book

    def read_settings(self) -> None:
        self.secrets = any(bool(record.get(SECRETS)) for _, record in self.book.living("settings"))

    def end(self) -> Kept:
        self.kept.clock = self.clock.last
        self.kept.unsent = [(record, name, before) for (record, name), before in self.unsent.items()]
        return self.kept

    def put(self, id: uuid.UUID, record: Record, name: str, value: Any) -> None:
        """Somebody changed it here."""
        before = record.fields.get(name)
        self.unsent.setdefault((id, name), before.at if before is not None else "")
        record.put(name, value, self.clock.now())

    def forget(self, ids: Iterable[uuid.UUID]) -> None:
        """What was here under these records is no more."""
        for id in ids:
            for known in (
                self.kept.here,
                self.kept.seen,
                self.kept.refused,
                self.kept.held,
                self.kept.asking,
            ):
                known.pop(id, None)


SECRETS = "secrets"
