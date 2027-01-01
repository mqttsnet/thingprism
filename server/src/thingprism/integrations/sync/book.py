"""What is in the box: records, each with fields, each field with its value and the stamp of its last change.

An account, a login, a proxy, a pool, a computer and the vault's own settings are all records. A record has
an ID that is the same everywhere. It is never taken out: ``gone`` is a field like the others, so that a
computer that was away for long does not bring back what was deleted meanwhile. Everything else of it goes
at once: a password that was deleted is nowhere any more.

**Two books become one** field by field: the later stamp wins, whatever the order and however often it is
done (``merge``). A field nobody here knows, written by a later version, is kept as it is. Values are
checked by whoever puts them to use, not here.

**The same thing twice.** Two computers may add the same account before they hear of each other. ``fold``
makes one of the two: the smaller ID stays and the other one points to it (``same_as``). Every computer
comes to the same result by itself.

**It must stay readable.** What ``load`` refuses, no computer could ever open again, so nothing may leave a
computer that it would not take back (``checked``), and what only grows is kept short (``settle``).
"""

import hashlib
import hmac
import json
import uuid
from collections.abc import Collection, Iterable, Iterator, Mapping, MutableMapping
from typing import Annotated, Any, Literal, NamedTuple

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from ..providers.common import who
from .stamps import STAMP

VERSION = 1
MAX_RECORDS = 20_000
MAX_FIELDS = 300
MAX_NAME = 600
KEPT_TAGS = 200
"""Tags of one account, with the marks of those that were taken off. When there are more, the oldest go. A
tag comes back by that only from a computer that missed two hundred later changes to them."""

GONE, SAME_AS, TWIN, OTHER, TAG = "gone", "same_as", "twin", "other:", "tag:"
WEIGHTY: Mapping[str, frozenset[str]] = {
    "account": frozenset({"note", "otp"}),
    "login": frozenset({"key"}),
    "proxy": frozenset({"endpoint"}),
}
"""Fields that are lost for good when two computers changed them without knowing of each other. The value
that did not win is kept as ``other:<field>`` until somebody has chosen."""
_FIRST = "0" * 24

Stamp = Annotated[str, StringConstraints(pattern=rf"^{STAMP.pattern}$")]
Name = Annotated[str, StringConstraints(min_length=1, max_length=MAX_NAME)]
Kind = Annotated[str, StringConstraints(pattern=r"^[a-z]{1,16}$")]


class BookRefused(Exception):
    """``newer``: written by a later version. ``damaged``: nothing we can read."""

    def __init__(self, why: Literal["newer", "damaged"]) -> None:
        super().__init__(why)
        self.why = why


class Value(NamedTuple):
    v: Any
    at: Stamp


class Record(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    kind: Kind
    by: uuid.UUID
    """The computer that made it."""
    fields: dict[Name, Value] = Field(default_factory=dict, max_length=MAX_FIELDS, repr=False)

    def get(self, name: str, default: Any = None) -> Any:
        found = self.fields.get(name)
        return default if found is None else found.v

    def put(self, name: str, value: Any, at: str) -> None:
        self.fields[name] = Value(value, at)

    @property
    def gone(self) -> bool:
        return bool(self.get(GONE))


Unsent = MutableMapping[tuple[uuid.UUID, str], str]
"""What was changed here and is in no box yet: record and field -> the stamp it had before, or empty."""


class Book(BaseModel):
    model_config = ConfigDict(hide_input_in_errors=True)

    version: Literal[1] = VERSION
    salt: str = Field(min_length=16, max_length=64, repr=False)
    """For ``digest``. The same for as long as there is this vault."""
    records: dict[uuid.UUID, Record] = Field(default_factory=dict, max_length=MAX_RECORDS)
    earlier: dict[int, str] = Field(default_factory=dict, repr=False)
    """``boxes.Key.successor`` of every key before the present one, in base64, by epoch."""

    # ------------------------------------------------------------ reading

    @classmethod
    def load(cls, data: bytes) -> "Book":
        try:
            return cls.model_validate_json(data)
        except ValidationError as exc:
            newer = any(e["loc"] == ("version",) for e in exc.errors(include_input=False, include_url=False))
            raise BookRefused("newer" if newer else "damaged") from None

    def dump(self) -> bytes:
        return self.model_dump_json().encode()

    def checked(self) -> bytes:
        """As ``dump``, for what leaves this computer: read back with the rules of the reader. Raises
        ``BookRefused``."""
        written = self.dump()
        if Book.load(written) != self:
            raise BookRefused("damaged")
        return written

    def resolve(self, id: uuid.UUID) -> uuid.UUID:
        """The record that stands for this one."""
        while (record := self.records.get(id)) is not None:
            further = _pointed(record)
            if further is None or further >= id or further not in self.records:
                break
            id = further
        return id

    def living(self, kind: str) -> Iterator[tuple[uuid.UUID, Record]]:
        """In the order in which they were made."""
        for id, record in sorted(self.records.items()):
            if record.kind == kind and not record.gone and self.resolve(id) == id:
                yield id, record

    def last(self) -> str:
        """The latest stamp in it."""
        return max((value.at for r in self.records.values() for value in r.fields.values()), default="")

    def digest(self, provider: str, api_key: str) -> str:
        """Names an API key to the other computers without telling it: it is in the book also when the keys
        themselves are not."""
        said = f"{provider}\0{api_key}".encode()
        return hmac.new(self.salt.encode(), said, hashlib.sha256).hexdigest()[:32]


# ------------------------------------------------------------------ two become one


def merge(mine: Book, theirs: Book, unsent: Unsent | None = None) -> None:
    """Take ``theirs`` into ``mine``. With ``unsent``, what both changed without knowing of each other is
    noticed, and nothing of weight is lost."""
    for id, record in theirs.records.items():
        own = mine.records.get(id)
        if own is None:
            mine.records[id] = record.model_copy(deep=True)
            continue
        # What was settled comes first, so that it does not hide a contradiction found now.
        for name, value in sorted(record.fields.items(), key=lambda f: not f[0].startswith(OTHER)):
            before = (unsent or {}).get((id, name))
            lost = _take(own, name, value)
            if lost is not None and before is not None and value.at != before:
                _keep_other(own, name, lost)
    for epoch, successor in theirs.earlier.items():
        mine.earlier.setdefault(epoch, successor)


def _take(own: Record, name: str, value: Value) -> Value | None:
    """The later one stays. Returns the one that does not, if it was another."""
    present = own.fields.get(name)
    if present is None or value == present:
        own.fields[name] = value
        return None
    own.fields[name], lost = (value, present) if _order(value) > _order(present) else (present, value)
    return lost


def _keep_other(own: Record, name: str, lost: Value) -> None:
    stays = own.fields[name]
    if name not in WEIGHTY.get(own.kind, ()) or stays.v == lost.v or is_empty(stays.v) or is_empty(lost.v):
        return
    present = own.fields.get(OTHER + name)
    # With the stamp of one that says it is settled, this wins: see ``_order``.
    at = max(stays.at, present.at) if present is not None else stays.at
    own.fields[OTHER + name] = Value({"v": lost.v, "at": lost.at}, at)


def _order(value: Value) -> tuple[str, str]:
    """Two values hardly ever have the same stamp. When they do, all computers still agree: something wins
    over ``null``."""
    return value.at, "" if value.v is None else json.dumps(value.v, sort_keys=True, ensure_ascii=False)


def is_empty(value: Any) -> bool:
    return value is None or value == "" or value == [] or value == {}


# ------------------------------------------------------------------ the same thing twice


def settle(book: Book) -> None:
    """After every merge: make one of what two computers added each for itself, and put away what nobody
    needs. Uses no clock and asks nobody, so that every computer that has the same book gets the same."""
    _carry(book)
    _join(book, _same_proxies(book))
    _join(book, _same_accounts(book))
    _join(book, _same_logins(book))
    for id, record in book.records.items():
        _put_away(record, folded=book.resolve(id) != id)


def _put_away(record: Record, *, folded: bool) -> None:
    """Of a deleted record its mark stays, and of a folded one where it leads: its values are over there."""
    if record.gone or folded:
        record.fields = {n: v for n, v in record.fields.items() if n in (GONE, SAME_AS, TWIN)}
        return
    tags = [name for name in record.fields if name.startswith(TAG)]
    for name in sorted(tags, key=lambda n: (record.fields[n].at, n), reverse=True)[KEPT_TAGS:]:
        del record.fields[name]


def _join(book: Book, pairs: Collection[tuple[uuid.UUID, uuid.UUID]]) -> None:
    for one, other in sorted(pairs):
        kept, folded = sorted((book.resolve(one), book.resolve(other)))
        if kept != folded:
            book.records[folded].fields[SAME_AS] = Value(kept.hex, _FIRST)
    if pairs:
        _carry(book)


def _carry(book: Book) -> None:
    """What is changed later in a folded record, by a computer that has not heard of it, counts too."""
    for id in sorted(book.records, reverse=True):  # it only ever points to a smaller one
        record, kept = book.records[id], book.resolve(id)
        if kept == id:
            continue
        target = book.records[kept]
        for name, value in record.fields.items():
            if name in (SAME_AS, TWIN):
                continue
            lost, settled = _take(target, name, value), target.fields.get(OTHER + name)
            if lost is not None and (settled is None or value.at > settled.at):
                _keep_other(target, name, lost)


def _pointed(record: Record) -> uuid.UUID | None:
    value = record.get(SAME_AS)
    try:
        return uuid.UUID(hex=value) if isinstance(value, str) else None
    except ValueError:
        return None


def _same_proxies(book: Book) -> set[tuple[uuid.UUID, uuid.UUID]]:
    """No list has the same address twice."""
    first: dict[str, uuid.UUID] = {}
    pairs: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for id, record in book.living("proxy"):
        if (name := proxy_name(record.get("endpoint"))) is not None and first.setdefault(name, id) != id:
            pairs.add((first[name], id))
    return pairs


def proxy_name(endpoint: Any) -> str | None:
    """By what a proxy is told from another: one seller's address may serve many user names."""
    if not isinstance(endpoint, dict) or not endpoint.get("host"):
        return None
    return json.dumps([str(endpoint["host"]).lower(), endpoint.get("port"), endpoint.get("username") or None])


def _same_logins(book: Book) -> set[tuple[uuid.UUID, uuid.UUID]]:
    """An account has one login for each provider."""
    first: dict[tuple[uuid.UUID, str], uuid.UUID] = {}
    pairs: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for id, record in book.living("login"):
        account = account_of(book, record)
        if account is not None:
            place = (account, str(record.get("provider")))
            if first.setdefault(place, id) != id:
                pairs.add((first[place], id))
    return pairs


def account_of(book: Book, login: Record) -> uuid.UUID | None:
    """The living account a login belongs to."""
    id = reference(login.get("account"))
    account = book.resolve(id) if id is not None else None
    record = book.records.get(account) if account is not None else None
    return account if record is not None and record.kind == "account" and not record.gone else None


def reference(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(hex=value) if isinstance(value, str) else None
    except ValueError:
        return None


def _same_accounts(book: Book) -> set[tuple[uuid.UUID, uuid.UUID]]:
    """Two that one computer made stay two: somebody wanted it so. So does one that was added although it
    was known to be there (``twin``)."""
    known: dict[str, list[tuple[uuid.UUID, Record]]] = {}
    pairs: set[tuple[uuid.UUID, uuid.UUID]] = set()
    crowded = crowded_in(book)
    for _, login in book.living("login"):
        account = account_of(book, login)
        if account is None:
            continue
        for name in names_of(login):
            for other, theirs in known.setdefault(name, []):
                if other != account and is_same(login, theirs, crowded) and _by_two(book, account, other):
                    pairs.add((min(account, other), max(account, other)))
            known[name].append((account, login))
    return pairs


def _by_two(book: Book, one: uuid.UUID, other: uuid.UUID) -> bool:
    a, b = book.records[one], book.records[other]
    return a.by != b.by and not a.get(TWIN) and not b.get(TWIN)


def names_of(login: Record) -> list[str]:
    """Everything a login can be recognised by. Whether two are the same says ``is_same``."""
    person, _ = who.parts(str(login.get("identity") or ""))
    found = (("digest", login.get("digest")), ("identity", person), ("email", login.get("email")))
    return [f"{login.get('provider')}\0{what}\0{str(value).lower()}" for what, value in found if value]


def crowded_in(book: Book, more: Iterable[str | None] = ()) -> frozenset[str]:
    """The people who are in several workspaces at a vendor, as far as the book and ``more`` say."""
    return who.crowded([*(login.get("identity") for _, login in book.living("login")), *more])


def is_same(a: Record, b: Record, crowded: Collection[str] = ()) -> bool:
    """The rule of importing (``modules/transfer/comparing.py``): a key by itself, a sign-in by what the
    vendor calls it, and by its address only when one of the two has nothing better. ``crowded``: of whose
    logins one that does not say its workspace could be any, so it is none of them for certain."""
    if a.get("provider") != b.get("provider"):
        return False
    if a.get("digest") or b.get("digest"):
        return a.get("digest") == b.get("digest")
    if a.get("identity") and b.get("identity"):
        return who.same(a.get("identity"), b.get("identity"), crowded)
    one, other = a.get("email"), b.get("email")
    return bool(one and other and str(one).lower() == str(other).lower())
