"""Whose computers they are, as the book has it: every computer is a record, and the vault has one too."""

import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from thingprism.integrations.sync.book import Book, Record
from thingprism.integrations.sync.stamps import moment

from .kept import SECRETS, Round
from .keys import b64, unb64

RECOVERY, SAVED = "recovery", "recovery_saved"
NAME, PUBLIC, WROTE = "name", "public", "wrote"


@dataclass(frozen=True, slots=True)
class Computer:
    id: uuid.UUID
    name: str
    public: bytes
    wrote_at: float | None
    """Seconds since 1970, by its own clock, of the last box it wrote. The server cannot make it up."""


def computers(book: Book) -> dict[uuid.UUID, Computer]:
    found = {}
    for id, record in book.living("computer"):
        public, wrote = _key(record.get(PUBLIC)), record.fields.get(WROTE)
        if public is not None:
            at = moment(wrote.at) if wrote is not None else None
            found[id] = Computer(id, str(record.get(NAME) or ""), public, at)
    return found


def _key(value: Any) -> bytes | None:
    try:
        raw = unb64(value) if isinstance(value, str) else b""
    except ValueError:
        return None
    return raw if len(raw) == 32 else None


def add_computer(round: Round, id: uuid.UUID, name: str, public: bytes) -> None:
    record = Record(kind="computer", by=round.computer)
    round.book.records[id] = record
    round.put(id, record, NAME, name[:80])
    round.put(id, record, PUBLIC, b64(public))


def call_it(round: Round, id: uuid.UUID, name: str) -> None:
    """What this computer is called now. Nobody else writes that, so two never argue about it."""
    record = round.book.records[id]
    if record.get(NAME) != name[:80]:
        round.put(id, record, NAME, name[:80])


def settings(book: Book) -> tuple[uuid.UUID, Record]:
    return next(iter(book.living("settings")))


def new_vault(round: Round, recovery: bytes) -> uuid.UUID:
    id = uuid.uuid4()
    record = Record(kind="settings", by=round.computer)
    round.book.records[id] = record
    round.put(id, record, SECRETS, False)
    set_recovery(round, recovery)
    return id


def set_recovery(round: Round, public: bytes) -> None:
    id, record = settings(round.book)
    round.put(id, record, RECOVERY, b64(public))
    round.put(id, record, SAVED, False)


def recovery_of(book: Book) -> bytes:
    _, record = settings(book)
    return unb64(str(record.get(RECOVERY)))


def is_from_us(book: Book, own: Book, id: uuid.UUID, marks: Sequence[str]) -> bool:
    """Whether what stands beside our name was written by us: only the computer itself writes it, with every
    box. An earlier one is from us in any case: nobody writes a box without having read the one before, and
    so nobody writes under our number after us without our seeing it first."""
    there, here = (b.records[id].fields.get(WROTE) if id in b.records else None for b in (book, own))
    return there is None or there.v in marks or (here is not None and there.at <= here.at)


def earlier_of(book: Book) -> Mapping[int, bytes]:
    return {epoch: unb64(successor) for epoch, successor in book.earlier.items()}
