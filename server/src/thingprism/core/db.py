"""Database engine, session factory and declarative base shared by all modules."""

import asyncio
import contextlib
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import UTC, datetime
from typing import Annotated, Any, ClassVar
from weakref import WeakKeyDictionary

from anyio import from_thread, to_thread
from fastapi import Depends, Request
from sqlalchemy import (
    JSON,
    Connection,
    DateTime,
    Dialect,
    Engine,
    MetaData,
    create_engine,
    event,
    inspect,
    select,
    update,
)
from sqlalchemy.exc import DataError, DBAPIError, IntegrityError
from sqlalchemy.exc import TimeoutError as NoConnection
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.orm.util import identity_key
from sqlalchemy.types import TypeDecorator

from .schemas import Reason


class UTCDateTime(TypeDecorator[datetime]):
    """Timezone-aware UTC timestamps on every dialect (SQLite drops the offset otherwise)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime; use thingprism.core.db.utcnow()")
        value = value.astimezone(UTC)
        return value.replace(tzinfo=None) if dialect.name == "sqlite" else value

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=UTC)
        return value


class ReasonColumn(TypeDecorator[Reason]):
    """A ``Reason`` with its parameters, kept as JSON; no reason is SQL NULL."""

    impl = JSON(none_as_null=True)
    cache_ok = True

    def process_bind_param(self, value: Reason | None, dialect: Dialect) -> dict[str, Any] | None:
        return None if value is None else value.model_dump()

    def process_result_value(self, value: dict[str, Any] | None, dialect: Dialect) -> Reason | None:
        return None if value is None else Reason.model_validate(value)


NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map: ClassVar[dict[Any, Any]] = {datetime: UTCDateTime(), Reason: ReasonColumn()}


def utcnow() -> datetime:
    return datetime.now(UTC)


class Timestamped:
    created_at: Mapped[datetime] = mapped_column(default=utcnow)


CONNECTIONS = 40
"""As many as there are threads. PostgreSQL allows 100 unless somebody has set something else."""
TURNS = 32
"""How many requests may have a connection at once. A request keeps its own while it waits for a thread for
the next step, and in the threads others wait for a connection: if the requests had them all, nobody would get
on. The rest is for whoever opens a session inside a thread and closes it there: the background work, live
streams, computers, the gateway, and a request that needs a second one for a moment."""
WAIT_SECONDS = 30.0
"""For a turn, and for a connection. Afterwards it is a 503 (``core.errors``)."""


def create_db_engine(url: str) -> Engine:
    half = CONNECTIONS // 2
    kwargs: dict[str, Any] = {}
    if url != "sqlite://":  # that one is in memory, and has one connection
        kwargs = {"pool_size": half, "max_overflow": half, "pool_timeout": WAIT_SECONDS}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    engine = create_engine(url, **kwargs)
    if engine.dialect.name == "sqlite":
        event.listen(engine, "connect", _sqlite_pragmas)
        event.listen(engine, "savepoint", _sqlite_write_lock_before_savepoint)
    return engine


def _sqlite_pragmas(dbapi_connection: Any, _record: Any) -> None:
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=30000")
    cursor.close()


def _sqlite_write_lock_before_savepoint(conn: Connection, _name: str | None) -> None:
    """Take the write lock before a savepoint opens the transaction.

    pysqlite begins a transaction only before an INSERT, UPDATE or DELETE, so reads outside one see
    the latest data. A SAVEPOINT outside one opens a deferred transaction instead: its first read
    pins a snapshot, and if another connection (the runner's heartbeat, the scheduler) commits
    before its first write, SQLite refuses that write at once with "database is locked"
    (SQLITE_BUSY_SNAPSHOT), without waiting out busy_timeout. A savepoint is where a change begins,
    so begin it as a write: BEGIN IMMEDIATE waits for the lock like any other write."""
    dbapi_connection = conn.connection.dbapi_connection
    if dbapi_connection is not None and not dbapi_connection.in_transaction:
        dbapi_connection.execute("BEGIN IMMEDIATE")


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine, expire_on_commit=False)


_turns: WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = WeakKeyDictionary()


class _Turn:
    """What a request has while it works: one of the ``TURNS``, and a thread for its steps."""

    def __init__(self, turns: asyncio.Semaphore) -> None:
        self._turns = turns
        self._threads = to_thread.current_default_thread_limiter()
        self._held = False

    async def take(self) -> None:
        try:
            async with asyncio.timeout(WAIT_SECONDS):
                await self._turns.acquire()
        except TimeoutError:
            raise NoConnection("no request has given its connection back") from None
        self._held = True

    def give_back(self) -> None:
        if self._held:
            self._held = False
            self._turns.release()

    def step_aside(self) -> None:
        """The thread stays, but no longer counts among those there are for everybody."""
        self.give_back()
        self._threads.total_tokens += 1

    async def come_back(self) -> None:
        try:
            await self.take()
        finally:
            self._threads.total_tokens -= 1


async def wait_for_a_turn() -> AsyncIterator[_Turn]:
    """Whoever is one too many waits here, where that takes neither a thread nor a connection."""
    turn = _Turn(_turns.setdefault(asyncio.get_running_loop(), asyncio.Semaphore(TURNS)))
    await turn.take()
    try:
        yield turn
    finally:
        turn.give_back()


_TURN = "thingprism.turn"


@contextlib.contextmanager
def only_waiting(session: Session) -> Iterator[None]:
    """Around the part of a request that only waits for something outside of this server, such as a person's
    computer, for seconds or minutes. It gives back what others need: its connection, its turn and its
    thread. Afterwards it waits for a turn like everybody, not longer than ``WAIT_SECONDS``.

    What was done so far has to be committed before, and what was read before is old afterwards: it is read
    again when it is looked at, and may be gone."""
    if session.in_transaction():
        raise RuntimeError("commit before you wait: a transaction would keep its rows, and the connection")
    turn: _Turn | None = session.info.get(_TURN)
    if turn is not None:  # None: not in a request, so there is nothing others wait for
        from_thread.run_sync(turn.step_aside)
    try:
        yield
    finally:
        session.expire_all()
        if turn is not None:
            from_thread.run(turn.come_back)


def get_session(
    request: Request, turn: Annotated[_Turn, Depends(wait_for_a_turn, scope="function")]
) -> Iterator[Session]:
    """One session per request, committed on success. Depend on it through ``DB``."""
    factory: sessionmaker[Session] = request.app.state.session_factory
    with factory() as session:
        session.info[_TURN] = turn
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise


# ------------------------------------------------------------------ two at the same moment
#
# Whoever looks and then writes may have looked at the same time as somebody else: both find the seat free,
# and both take it. SQLite lets one write after the other, but does not ask the second to look again.
# ``tests/together.py`` makes two meet at exactly that point.
#
# Who needs several rows takes them in one order, or two would wait for each other and PostgreSQL would end
# one of them: the workspace, the computer, the proxy, the account, then what hangs on it.


def hold_row[T: DeclarativeBase](
    session: Session, model: type[T], key: Any, *, to_delete: bool = False
) -> T | None:
    """Take a row before looking at what hangs on it, until the transaction ends. Whoever comes second waits,
    and then sees what the first has done. ``None``: it is gone.

    Nothing is changed. It does not get in the way of rows that only point to this one, except with
    ``to_delete``: then whoever is adding one is waited for, and nobody begins with another."""
    names = _key_names(model, key)
    one = [getattr(model, name) == part for name, part in names.items()]
    if to_delete:
        session.execute(select(*(getattr(model, name) for name in names)).where(*one).with_for_update())
    itself = {name: getattr(model, name) for name in list(names)[:1]}
    ask = update(model).where(*one).values(itself).returning(*(getattr(model, name) for name in names))
    if session.execute(ask.execution_options(synchronize_session=False)).first() is not None:
        return session.get(model, key, populate_existing=True)
    # Gone. What this session has read of it before must not be taken for the row.
    known = session.identity_map.get(identity_key(model, tuple(names.values())))
    if known is not None:
        session.expunge(known)
    return None


def _key_names(model: type[DeclarativeBase], key: Any) -> dict[str, Any]:
    names = [str(column.key) for column in inspect(model).primary_key]
    return dict(zip(names, key if isinstance(key, tuple) else (key,), strict=True))


def add_unless_there[T](session: Session, row: T, find: Callable[[], T | None]) -> tuple[T, bool]:
    """Add a row, or take the one that somebody else has added at this moment (``find``). Also returns
    whether it is new."""
    try:
        with session.begin_nested():
            session.add(row)
            session.flush()
    except IntegrityError:
        there = find()
        if there is None:  # it was something else
            raise
        return there, False
    return row, True


def get_or_add[T: DeclarativeBase](session: Session, model: type[T], key: Any, **values: Any) -> T:
    """The row with this key; made with ``values`` when there is none. For what exists once and is made when
    it is needed first: settings, counters."""
    row = session.get(model, key)
    if row is not None:
        return row
    new = model(**_key_names(model, key), **values)
    return add_unless_there(session, new, lambda: session.get(model, key, populate_existing=True))[0]


def collided(exc: BaseException) -> bool:
    """Whether a statement failed because of somebody else at the same moment, and not because it is wrong:
    a row was added twice, what it points to has just gone, or two transactions waited for each other."""
    state = getattr(getattr(exc, "orig", None), "sqlstate", None)
    if state is not None:
        return state in ("23505", "23503", "40001", "40P01")
    return isinstance(exc, IntegrityError) and any(
        words in str(exc.orig) for words in ("UNIQUE constraint failed", "FOREIGN KEY constraint failed")
    )


def not_storable(exc: DBAPIError) -> bool:
    """Whether a text holds what PostgreSQL has no place for: a NUL. SQLite takes it."""
    if getattr(exc.orig, "sqlstate", None) in ("22021", "22P05"):  # said by the server
        return True
    return isinstance(exc, DataError) and "NUL (0x00)" in str(exc.orig)  # said by the driver


TRIES = 3


def step_again[T](session: Session, work: Callable[[], T]) -> T:
    """Part of a transaction, once more when somebody else was in the way at this moment. For what nobody
    would send again: the report of a computer."""
    for left in range(TRIES - 1, -1, -1):
        try:
            with session.begin_nested():
                return work()
        except DBAPIError as exc:
            if not left or not collided(exc):
                raise
    raise AssertionError("unreachable")


def transaction_again[T](factory: sessionmaker[Session], work: Callable[[Session], T]) -> T:
    """The same for a whole transaction, for work that no request of the web app waits for."""
    for left in range(TRIES - 1, -1, -1):
        try:
            with factory.begin() as session:
                return work(session)
        except DBAPIError as exc:
            if not left or not collided(exc):
                raise
    raise AssertionError("unreachable")


DB = Annotated[Session, Depends(get_session, scope="function")]
"""The request's session. ``scope="function"`` commits before the response is sent; with the
default scope FastAPI sends the response first, so a client could read stale data right after a
write, or get a success for a write whose commit then failed."""
