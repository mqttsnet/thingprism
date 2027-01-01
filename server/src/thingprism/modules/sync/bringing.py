"""One look at this list and at the book: what was changed here, what others have changed, and what of it
somebody has to decide.
"""

import uuid
from collections.abc import Collection, Mapping

from thingprism.core.errors import AppError
from thingprism.core.invocation import Via, ViaKind, acting_via
from thingprism.integrations.sync import book as books
from thingprism.integrations.sync.book import GONE, OTHER, Book, Record
from thingprism.modules.accounts import service as accounts
from thingprism.modules.pools import service as pools
from thingprism.modules.proxies import service as proxies

from . import listing, taking
from .kept import Round
from .listing import SECRET, Ref, Thing
from .noting import are_many, as_records, delete, note, records_here


def bring_in(round: Round, theirs: Book | None = None, *, first: bool = False) -> None:
    """One look at the list: what was changed here goes into the book, what ``theirs`` says goes into both.
    In one transaction, so that nothing is changed in between.

    ``first``: this list and ``theirs`` have never met. Then there is no telling what was changed when, and
    the book counts; what is only here is added to it."""
    if not first:
        note(round)
    if theirs is not None:
        books.merge(round.book, theirs, round.unsent)
    books.settle(round.book)
    round.clock.seen(round.book.last())
    round.read_settings()
    if not round.secrets:
        _wipe_secrets(round)
    _follow(round)
    # Once more: now there may be fields to compare that were not synced before, and other records for what
    # is here.
    things = {t.ref: t for t in note(round, first=first)}
    with acting_via(Via(ViaKind.SYNC, None, "同步")):
        taking.take_over(round)
        _gone(round, things)
    _look_again(round)


def _wipe_secrets(round: Round) -> None:
    """They were switched off: also those a computer wrote that had not heard of it."""
    for id, record in round.book.records.items():
        for name in SECRET:
            for each in (name, OTHER + name):
                if record.get(each) is not None:
                    round.put(id, record, each, None)


def _follow(round: Round) -> None:
    """Records that were folded into others: what is here belongs to the one that stayed."""
    kept, book = round.kept, round.book
    for id, local in list(kept.here.items()):
        stands = book.resolve(id)
        if stands == id:
            continue
        if stands not in kept.here:
            seen = kept.seen.get(id, {})
            round.forget([id])
            kept.here[stands], kept.seen[stands] = local, seen
        # Otherwise both are in this list, and this one goes: see ``_gone``.


def _look_again(round: Round) -> None:
    """How the list is now is what the next look compares with."""
    records = records_here(round)
    for thing in listing.read(round, taken_over=True):
        if (id := records.get(thing.ref)) is not None:
            round.kept.seen[id] = as_records(thing.fields, records)


# ------------------------------------------------------------------ what is gone


def _gone(round: Round, things: Mapping[Ref, Thing]) -> None:
    kept, book, records = round.kept, round.book, records_here(round)
    gone = {id: things[ref] for ref, id in records.items() if _is_gone(round, id) and ref in things}
    for id in [id for id in kept.held if id not in gone]:
        del kept.held[id]  # somebody has brought it back
    accounts_gone = [id for id in gone if book.records[id].kind == "account"]
    many = are_many(len(accounts_gone), sum(t.kind == "account" for t in things.values()))
    for id in accounts_gone:
        if many or gone[id].signed_in or id in kept.held:  # what was asked once waits for its answer
            kept.held.setdefault(id, _since(book.records[id]))
        else:
            remove(round, id)
    for id, thing in gone.items():
        record = book.records[id]
        if record.kind == "login" and id in kept.here:
            if records.get(thing.fields["account"]) in kept.held:
                continue
            if thing.signed_in or id in kept.held:
                kept.held.setdefault(id, _since(record))
            else:
                remove(round, id)
    for id in [id for id in gone if book.records[id].kind in ("pool", "proxy")]:
        remove(round, id)


def _is_gone(round: Round, id: uuid.UUID) -> bool:
    """Deleted, or folded into another one that is in this list too."""
    record = round.book.records[id]
    return record.gone or round.book.resolve(id) != id


def _since(record: Record) -> str:
    return record.fields[GONE].at if GONE in record.fields else ""


def remove(round: Round, id: uuid.UUID) -> None:
    """Take it out of this list. What still needs it keeps it: a proxy somebody goes through stays."""
    session, ctx, local = round.session, round.ctx, round.kept.here[id]
    kind = round.book.records[id].kind
    if kind == "proxy" and _bring_back(round, id):
        return
    rows = [row.id for row in _rows(round, id)] if kind == "account" else []
    with_it = [i for ref, i in records_here(round).items() if ref.kind == "login" and ref.local in rows]
    try:
        with session.begin_nested():
            if kind == "account":
                for row_id in rows[:1]:
                    accounts.delete(session, ctx, row_id)
            elif kind == "login":
                accounts.delete_login(session, ctx, local)
            elif kind == "pool":
                pools.delete(session, ctx, local)
            else:
                proxies.delete(session, ctx, local, None)
    except AppError:
        return  # it is asked again at the next look, when nobody may need it any more
    round.forget([id, *with_it])
    round.changed += 1


def _rows(round: Round, account: uuid.UUID) -> list[accounts.Account]:
    return accounts.of_identity(round.session, round.ctx.workspace_id, round.kept.here[account])


def _bring_back(round: Round, id: uuid.UUID) -> bool:
    """Whether another computer has given it to an account meanwhile that is not deleted: then it is needed
    everywhere, and this computer still knows it."""
    if any(books.reference(r.get("proxy")) == id for _, r in round.book.living("account")):
        _restore(round, id)
        return True
    return False


def _restore(round: Round, id: uuid.UUID) -> None:
    """Back everywhere, as it is in this list."""
    record = round.book.records[id]
    round.put(id, record, GONE, False)
    for name, value in round.kept.seen.get(id, {}).items():
        if not books.is_empty(value) and (name not in SECRET or round.secrets):
            round.put(id, record, name, value)
    round.kept.held.pop(id, None)


# ------------------------------------------------------------------ what somebody has decided


def decide(round: Round, ids: Collection[uuid.UUID], *, away: bool) -> None:
    """What was deleted on one computer and not on the others: ``away`` everywhere, or back everywhere.
    ``ids`` that nobody asks about any more are left alone."""
    for id in ids:
        if id in round.kept.held:
            if away:
                remove(round, id)
            else:
                _keep(round, id)
        elif id in round.kept.asking:
            if away:
                delete(round, id)
            # Otherwise it is unknown here from now on, and made again from the book.
            round.forget([id, *_logins_of(round, id)])


def _keep(round: Round, id: uuid.UUID) -> None:
    if round.book.resolve(id) != id:  # the same as another one, and wanted all the same: a record of its own
        round.forget([id])
        return
    _restore(round, id)
    if round.book.records[id].kind == "account":
        rows = {Ref("login", row.id) for row in _rows(round, id)}
        for login in [i for ref, i in records_here(round).items() if ref in rows]:
            _restore(round, login)


def _logins_of(round: Round, account: uuid.UUID) -> list[uuid.UUID]:
    book = round.book
    return [i for i, r in book.records.items() if r.kind == "login" and _names(book, r, account)]


def _names(book: Book, login: Record, account: uuid.UUID) -> bool:
    ref = books.reference(login.get("account"))
    return ref is not None and book.resolve(ref) == account
