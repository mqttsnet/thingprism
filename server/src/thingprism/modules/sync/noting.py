"""What somebody changed in this list since the last look, written into the book.

The list is compared with how it was then (``Kept.seen``), so nothing has to be told by the modules it
belongs to, and what the book says otherwise is not taken for a change made here.
"""

import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any

from thingprism.core.ids import uuid7
from thingprism.integrations.providers.base import LoginMethod
from thingprism.integrations.providers.common import who
from thingprism.integrations.sync import book as books
from thingprism.integrations.sync.book import GONE, OTHER, TAG, TWIN, WEIGHTY, Record, is_empty

from . import listing
from .kept import Round
from .listing import ONCE, Ref, Thing

MANY = 5
"""More accounts than this, or more than a third of the list, are not deleted in one go without a word. One
alone never counts as many: in a short list it would be more than a third each time."""


def note(round: Round, *, first: bool = False) -> list[Thing]:
    """``first``: this list is compared with the book for the first time. Then names count, too; later two
    of one name are two. Returns the list as it is."""
    things = listing.read(round)
    recognise(round, things, names=first)
    records = records_here(round)
    for thing in things:
        if thing.ref not in records:
            records[thing.ref] = _new(round, thing, things)
    for thing in things:
        id = records[thing.ref]
        if not round.book.records[id].gone:  # else somebody has to decide first
            _compare(round, id, thing, as_records(thing.fields, records))
    _deleted(round, things)
    return things


def records_here(round: Round) -> dict[Ref, uuid.UUID]:
    book = round.book.records
    return {Ref(book[id].kind, local): id for id, local in round.kept.here.items() if id in book}


def as_records(value: Any, records: Mapping[Ref, uuid.UUID]) -> Any:
    """With the IDs everybody uses in the place of those of this list."""
    if isinstance(value, Ref):
        found = records.get(value)
        return found.hex if found is not None else None
    if isinstance(value, dict):
        return {name: as_records(part, records) for name, part in value.items()}
    if isinstance(value, list):
        return [found for part in value if (found := as_records(part, records)) is not None]
    return value


# ------------------------------------------------------------------ which record is it


def recognise(round: Round, things: Iterable[Thing], *, names: bool = False) -> None:
    """Find the records of what is here and has none, or whose record was deleted while another one of the
    same is there: somebody has added it again on another computer. ``names``: where nothing else says which
    one it is, its name does. That is so for pools, and for an account whose key never came here: a computer
    that was in sync before has those."""
    book = round.book
    present = {thing.ref for thing in things}
    bound = {
        ref: id for ref, id in records_here(round).items() if ref in present and not book.records[id].gone
    }
    taken = set(bound.values())
    lone = [thing for thing in things if thing.ref not in bound]
    if not lone:
        return
    logins = [thing for thing in lone if thing.kind == "login"]
    proxies = {books.proxy_name(r.get("endpoint")): id for id, r in book.living("proxy") if id not in taken}
    for thing in lone:
        found: uuid.UUID | None = None
        if thing.kind == "proxy" and "endpoint" in thing.fields:
            found = proxies.pop(books.proxy_name(thing.fields["endpoint"]), None)
        elif thing.kind == "account":
            own = _logins_of(thing, logins)
            found = _same_account(round, own, taken, things)
            if found is None and names:
                found = _same_by_name(round, thing, own, taken)
        elif thing.kind == "pool" and names:
            found = _same_pool(round, thing, taken)
        if found is not None:
            _bind(round, found, thing.ref)
            taken.add(found)
    accounts = records_here(round)
    for login in logins:
        account = accounts.get(login.fields["account"])
        for id, record in book.living("login"):
            same = id not in taken and record.get("provider") == login.fields["provider"]
            if same and account is not None and books.account_of(book, record) == account:
                _bind(round, id, login.ref)
                taken.add(id)
                break


def _bind(round: Round, record: uuid.UUID, ref: Ref) -> None:
    before = records_here(round).get(ref)
    round.forget([record] if before is None else [before, record])
    round.kept.here[record] = ref.local


def _logins_of(account: Thing, things: Iterable[Thing]) -> list[Thing]:
    return [t for t in things if t.kind == "login" and t.fields["account"] == account.ref]


def _same_account(
    round: Round, own: Sequence[Thing], taken: Collection[uuid.UUID], things: Iterable[Thing]
) -> uuid.UUID | None:
    mine = [Record(kind="login", by=round.computer) for _ in own]
    for record, login in zip(mine, own, strict=True):
        for name in ("provider", "digest", "identity", "email"):
            record.put(name, login.fields.get(name), "")
    crowded = books.crowded_in(round.book, (t.fields.get("identity") for t in things if t.kind == "login"))
    for _, record in round.book.living("login"):
        account = books.account_of(round.book, record)
        known = account is not None and account not in taken
        if known and any(books.is_same(record, m, crowded) for m in mine):
            return account
    return None


def _same_by_name(
    round: Round, thing: Thing, own: Sequence[Thing], taken: Collection[uuid.UUID]
) -> uuid.UUID | None:
    """An account with a key in the book, and here the same without one."""
    keyless = [login.fields for login in own if login.fields["method"] == LoginMethod.API_KEY]
    if len(keyless) != len(own) or any(login.get("digest") for login in keyless):
        return None
    for _, record in round.book.living("login"):
        account = books.account_of(round.book, record)
        if account is None or account in taken or not record.get("digest"):
            continue
        same = any(all(record.get(n) == login.get(n) for n in ("provider", "url")) for login in keyless)
        if same and round.book.records[account].get("name") == thing.fields["name"]:
            return account
    return None


def _same_pool(round: Round, thing: Thing, taken: Collection[uuid.UUID]) -> uuid.UUID | None:
    names = ("name", "use", "provider")
    return next(
        (
            id
            for id, record in round.book.living("pool")
            if id not in taken and all(record.get(n) == thing.fields[n] for n in names)
        ),
        None,
    )


def _new(round: Round, thing: Thing, things: Iterable[Thing]) -> uuid.UUID:
    id = uuid7()
    record = Record(kind=thing.kind, by=round.computer)
    round.book.records[id] = record
    round.kept.here[id] = thing.ref.local
    # One that was known to be there already was added a second time on purpose.
    if thing.kind == "account" and _same_account(round, _logins_of(thing, things), (), things) is not None:
        round.put(id, record, TWIN, True)
    return id


# ------------------------------------------------------------------ what is different


def _compare(round: Round, id: uuid.UUID, thing: Thing, now: dict[str, Any]) -> None:
    record = round.book.records[id]
    before = round.kept.seen.get(id, {})
    once = ONCE.get(thing.kind, frozenset())
    for name, value in now.items():
        there = record.fields.get(name)
        if name in once:
            if not is_empty(value) and (is_empty(record.get(name)) or _completes(round, name, value, record)):
                round.put(id, record, name, value)
        elif name in before:
            if value != before[name]:
                _change(round, id, record, name, value)
        elif there is None:
            if not is_empty(value) and name not in thing.usual:
                round.put(id, record, name, value)
        elif name.startswith(TAG) or (is_empty(there.v) and not is_empty(value)):
            if there.v != value:
                round.put(id, record, name, value)
        elif name in WEIGHTY.get(thing.kind, ()) and not is_empty(value) and value != there.v:
            _keep_other(round, id, record, name, value)
    for name in before:
        if name.startswith(TAG) and name not in now:
            _change(round, id, record, name, False)
    round.kept.seen[id] = now


def _completes(round: Round, name: str, value: Any, record: Record) -> bool:
    """The one thing that is added to what was written down once: the workspace at the vendor, by a computer
    whose tool tells it. Not where that workspace is in the book already: then there are two entries of it,
    and which one goes is for a person to say."""
    before = record.get(name)
    if name != "identity" or not who.same(value, before) or who.fuller(before, value) == before:
        return False
    there = (
        login for _, login in round.book.living("login") if login.get("provider") == record.get("provider")
    )
    return all(login.get(name) != value for login in there)


def _change(round: Round, id: uuid.UUID, record: Record, name: str, value: Any) -> None:
    round.put(id, record, name, value)
    if record.get(OTHER + name) is not None:  # whoever writes it anew has decided
        round.put(id, record, OTHER + name, None)
    round.kept.refused.get(id, {}).pop(name, None)


def _keep_other(round: Round, id: uuid.UUID, record: Record, name: str, value: Any) -> None:
    """The list of a computer that joins says something else. What is in the book stays, and this is there
    to be chosen."""
    if record.get(OTHER + name) is None:
        round.put(id, record, OTHER + name, {"v": value, "at": record.fields[name].at})


# ------------------------------------------------------------------ what is gone


def _deleted(round: Round, things: Iterable[Thing]) -> None:
    kept, book = round.kept, round.book
    present = {thing.ref for thing in things}
    gone = [
        id for ref, id in records_here(round).items() if ref not in present and not listing.exists(round, ref)
    ]
    accounts = [id for id in gone if book.records[id].kind == "account" and not book.records[id].gone]
    for id in [id for id in kept.asking if id not in accounts]:
        del kept.asking[id]  # it is back, or somebody else has deleted it as well
    left = sum(thing.kind == "account" for thing in things)
    if kept.asking or are_many(len(accounts), left + len(accounts)):
        now = round.clock.now()
        for id in accounts:
            kept.asking.setdefault(id, now)
    for id in gone:
        record = book.records[id]
        if id in kept.asking or (record.kind == "login" and _of_one_asked_about(round, record)):
            continue
        if not record.gone:
            delete(round, id)
        round.forget([id])


def are_many(count: int, of: int) -> bool:
    return count > MANY or (count > 1 and count * 3 > of)


def _of_one_asked_about(round: Round, login: Record) -> bool:
    return books.reference(login.get("account")) in round.kept.asking


def delete(round: Round, id: uuid.UUID) -> None:
    """Everywhere, with an account's logins."""
    record = round.book.records[id]
    if record.kind == "account":
        for login_id, login in list(round.book.living("login")):
            if books.account_of(round.book, login) == id:
                round.put(login_id, login, GONE, True)
    round.put(id, record, GONE, True)
