"""The box and what is in it, without a list and without a server: how it is locked, who gets the key, and
how several computers come to the same (integrations/sync)."""

import itertools
import json
import random
import uuid
from collections.abc import Callable
from typing import Any

import pytest

from thingprism.integrations.sync import boxes, codes
from thingprism.integrations.sync.book import (
    KEPT_TAGS,
    MAX_NAME,
    MAX_RECORDS,
    Book,
    BookRefused,
    Record,
    Unsent,
    merge,
    settle,
)
from thingprism.integrations.sync.boxes import BoxRefused, Key
from thingprism.integrations.sync.stamps import STAMP, Clock, moment

A, B, C = (uuid.UUID(int=n, version=4) for n in (0xA1, 0xB2, 0xC3))
VAULT = uuid.UUID(int=9, version=4)
SALT = "0123456789abcdef"


def ids(*numbers: int) -> list[uuid.UUID]:
    return [uuid.UUID(int=n) for n in numbers]


# ---------------------------------------------------------------- stamps


def test_what_was_seen_is_older_however_wrong_the_clock_is() -> None:
    late = Clock(A, wall=lambda: 5_000_000)
    early = Clock(B, wall=lambda: 1_000)  # its battery is empty: 1970
    theirs = late.now()
    early.seen(theirs)
    mine = early.now()
    assert mine > theirs and STAMP.fullmatch(mine) and moment(mine) == 5_000
    late.seen(mine)
    assert late.now() > mine


def test_stamps_of_one_computer_only_grow() -> None:
    clock = Clock(A, wall=lambda: 7)
    given = [clock.now() for _ in range(70_000)]  # more than the counter holds
    assert given == sorted(set(given))
    again = Clock(A, given[-1], wall=lambda: 3)  # restarted, and the clock was set back
    assert again.now() > given[-1]


def test_two_computers_never_give_the_same_stamp() -> None:
    assert Clock(A, wall=lambda: 7).now() != Clock(B, wall=lambda: 7).now()


# ---------------------------------------------------------------- the box

CONTENT = '{"note":"工作号 secret-word"}'.encode()


def alone(content: bytes, computers: int = 1) -> bytes:
    pair = boxes.new_pair()
    who = {uuid.uuid4(): pair[1] for _ in range(computers)}
    return boxes.pack(
        content, vault=VAULT, number=1, key=Key.new(), computers=who, recovery=pair[1], earlier={}
    )


class Vault:
    """Computers that share a box, as far as keys go."""

    def __init__(self) -> None:
        self.pairs = {c: boxes.new_pair() for c in (A, B, C)}
        self.code = codes.new_code()

    def pack(
        self, key: Key, *who: uuid.UUID, number: int = 1, earlier: dict[int, bytes] | None = None
    ) -> bytes:
        return boxes.pack(
            CONTENT,
            vault=VAULT,
            number=number,
            key=key,
            computers={c: self.pairs[c][1] for c in who},
            recovery=codes.public_of(codes.read_code(self.code) or ""),
            earlier=earlier or {},
        )

    def key(self, box: bytes, who: uuid.UUID, known: Key | None = None) -> Key:
        return boxes.key_for(boxes.read_label(box), who, self.pairs[who][0], known)


def refused(work: Callable[[], Any]) -> str:
    with pytest.raises(BoxRefused) as failed:
        work()
    return failed.value.why


def test_every_computer_opens_it_and_the_recovery_code_too() -> None:
    vault, key = Vault(), Key.new()
    box = vault.pack(key, A, B)
    label = boxes.read_label(box)
    assert (label.vault, label.epoch, label.number, set(label.given)) == (VAULT, 1, 1, {A, B})
    for who in (A, B):
        assert boxes.open_box(label, vault.key(box, who)) == CONTENT
    typed = codes.read_code(vault.code.lower().replace("-", " "))
    assert typed is not None
    assert boxes.open_box(label, boxes.key_for_code(label, codes.private_of(typed))) == CONTENT
    assert refused(lambda: vault.key(box, C)) == "not_for_us"
    other = codes.read_code(codes.new_code()) or ""
    assert refused(lambda: boxes.key_for_code(label, codes.private_of(other))) == "not_for_us"


def test_nothing_in_it_can_be_read_and_its_size_says_little() -> None:
    vault, key = Vault(), Key.new()
    box = vault.pack(key, A, B)
    assert b"secret-word" not in box and "工作号".encode() not in box
    for secret in (key.secret, key.content, key.successor, key.name, *vault.pairs[A]):
        assert not any(form in box for form in (secret, secret.hex().encode(), boxes._b64(secret).encode()))
    assert len(alone(b"x")) == len(alone(b"x" * 16_000)) < len(alone(b"x" * 17_000))
    assert repr(key) == "Key(epoch=1)"


def test_no_byte_of_it_can_be_changed() -> None:
    vault, key = Vault(), Key.new()
    box = vault.pack(key, A)
    places = [*range(0, len(box) - boxes.STEP), len(box) - 1000, len(box) - 1]
    for place in places:
        changed = bytearray(box)
        changed[place] ^= 1

        def read(data: bytes = bytes(changed)) -> bytes:
            label = boxes.read_label(data)
            return boxes.open_box(label, key if label.epoch == 1 else Key(label.epoch, key.secret))

        assert refused(read) in ("damaged", "newer")


@pytest.mark.parametrize(
    "wrong", [b"", b"x" * 13, b"\x89TPS\r\n\x1a\n\x01\xff\xff\xff\xff", b"x" * 5_000_000]
)
def test_nonsense_is_refused(wrong: bytes) -> None:
    assert refused(lambda: boxes.read_label(wrong)) == "damaged"


def test_a_later_version_says_so() -> None:
    box = bytearray(Vault().pack(Key.new(), A))
    box[8] = 2
    assert refused(lambda: boxes.read_label(bytes(box))) == "newer"


def test_after_a_removal_the_others_take_the_new_key_and_the_removed_one_has_nothing() -> None:
    vault, first = Vault(), Key.new()
    known = vault.key(vault.pack(first, A, B, C), B)
    second = Key.new(2)
    box = vault.pack(second, A, B, number=2, earlier={1: first.successor})
    assert vault.key(box, B, known) == second
    typed = codes.read_code(vault.code) or ""
    assert boxes.key_for_code(boxes.read_label(box), codes.private_of(typed)) == second
    assert refused(lambda: vault.key(box, C, first)) == "not_for_us"
    # It has the old key, and that opens nothing of the new box.
    assert refused(lambda: boxes.open_box(boxes.read_label(box), first)) == "damaged"
    assert refused(lambda: boxes.open_box(boxes.read_label(box), Key(2, first.secret))) == "damaged"


def test_a_computer_that_missed_several_removals_still_follows() -> None:
    vault = Vault()
    keys = [Key.new(n) for n in range(1, 6)]
    earlier = {k.epoch: k.successor for k in keys[:-1]}
    box = vault.pack(keys[-1], A, number=9, earlier=earlier)
    for known in keys[:-1]:
        assert vault.key(box, A, known) == keys[-1]


def test_a_key_the_server_made_is_not_taken() -> None:
    """HPKE needs only the public key, and does not say who sealed."""
    vault, first = Vault(), Key.new()
    theirs = Key.new(2)
    for proofs in ({}, {1: Key.new().successor}):
        box = vault.pack(theirs, A, number=2, earlier=proofs)
        assert refused(lambda box=box: vault.key(box, A, first)) == "unproven"


def test_a_proof_is_good_for_one_key_only() -> None:
    vault, first, second = Vault(), Key.new(), Key.new(2)
    real = boxes.read_label(vault.pack(second, A, earlier={1: first.successor}))
    forged = boxes.read_label(vault.pack(Key.new(2), A, earlier={1: Key.new().successor}))
    mixed = boxes.Label(VAULT, 2, 2, forged.given, forged.recovery, real.proofs, forged._head, forged._rest)
    assert refused(lambda: boxes.key_for(mixed, A, vault.pairs[A][0], first)) == "unproven"


def test_an_earlier_key_never_comes_back() -> None:
    vault, first, second = Vault(), Key.new(), Key.new(2)
    assert refused(lambda: vault.key(vault.pack(first, A, B, C), A, second)) == "unproven"


def test_what_a_server_would_not_take_is_not_made() -> None:
    assert refused(lambda: alone(b"x" * boxes.MAX_BOX)) == "too_large"
    assert refused(lambda: alone(b"x", boxes.MAX_COMPUTERS + 1)) == "too_large"


@pytest.mark.parametrize("typed", ["", "ABCD", "K7QF-2M9P-X4TD-9HWC", "O" * 28, "2" * 27, "2" * 29])
def test_what_cannot_be_a_recovery_code(typed: str) -> None:
    assert codes.read_code(typed) is None


# ---------------------------------------------------------------- merging


class Computer:
    """A computer with a book, as the module above would use it."""

    def __init__(self, id: uuid.UUID, book: Book, wall: Callable[[], int]) -> None:
        self.id, self.book, self.clock, self.unsent = id, book.model_copy(deep=True), Clock(id, wall=wall), {}

    unsent: Unsent

    def put(self, id: uuid.UUID, name: str, value: Any, kind: str = "account") -> None:
        record = self.book.records.setdefault(id, Record(kind=kind, by=self.id))
        before = record.fields.get(name)
        self.unsent.setdefault((id, name), before.at if before else "")
        record.put(name, value, self.clock.now())

    def meet(self, box: Book) -> Book:
        """Merge the box, and say what is put back."""
        merge(self.book, Book.load(box.dump()), self.unsent)
        settle(self.book)
        self.clock.seen(self.book.last())
        self.unsent.clear()
        return self.book.model_copy(deep=True)


def empty() -> Book:
    return Book(salt=SALT)


def computers(*clocks: int) -> list[Computer]:
    return [Computer(id, empty(), lambda ms=ms: ms) for id, ms in zip((A, B, C), clocks, strict=False)]


def test_later_wins_field_by_field() -> None:
    a, b = computers(1000, 2000)
    [x] = ids(1)
    a.put(x, "name", "工作")
    a.put(x, "color", "1")
    box = b.meet(a.meet(empty()))
    b.put(x, "name", "B 的名字")
    a.put(x, "color", "5")
    box = a.meet(b.meet(box))
    assert (box.records[x].get("name"), box.records[x].get("color")) == ("B 的名字", "5")


def test_what_both_changed_is_kept_when_it_matters() -> None:
    a, b = computers(1000, 2000)
    [x] = ids(1)
    a.put(x, "note", "第一次")
    a.put(x, "name", "甲")
    box = b.meet(a.meet(empty()))
    a.put(x, "note", "A 写的")
    a.put(x, "name", "A")
    b.put(x, "note", "B 写的")
    b.put(x, "name", "B")
    for order in ((a, b), (b, a)):
        first, second = (Computer(c.id, c.book, c.clock._wall) for c in order)
        for copy, c in zip((first, second), order, strict=True):
            copy.unsent = dict(c.unsent)
            copy.clock.seen(c.book.last())
        end = first.meet(second.meet(first.meet(box)))
        record = end.records[x]
        assert record.get("note") == "B 写的" and record.get("other:note")["v"] == "A 写的"
        assert record.get("name") == "B" and record.get("other:name") is None
        assert second.book == end


def test_one_after_the_other_is_no_contradiction() -> None:
    a, b = computers(9000, 1000)  # b's clock is behind, and still it is later
    [x] = ids(1)
    a.put(x, "note", "erst")
    box = b.meet(a.meet(empty()))
    b.put(x, "note", "dann")
    box = a.meet(b.meet(box))
    assert box.records[x].get("note") == "dann" and "other:note" not in box.records[x].fields


def test_clearing_or_the_same_text_is_no_contradiction() -> None:
    a, b = computers(1000, 2000)
    x, y = ids(1, 2)
    for one in (x, y):
        a.put(one, "note", "alt")
    box = b.meet(a.meet(empty()))
    a.put(x, "note", "")
    b.put(x, "note", "neu")
    a.put(y, "note", "gleich")
    b.put(y, "note", "gleich")
    box = a.meet(b.meet(a.meet(box)))
    assert all("other:note" not in box.records[one].fields for one in (x, y))


def test_a_deleted_one_does_not_come_back_with_a_change_nobody_knew_of() -> None:
    a, b = computers(1000, 2000)
    [x] = ids(1)
    a.put(x, "name", "weg")
    box = b.meet(a.meet(empty()))
    a.put(x, "gone", True)
    b.put(x, "name", "umbenannt")  # later
    box = a.meet(b.meet(a.meet(box)))
    assert box.records[x].gone and list(box.living("account")) == []
    assert box.records[x].fields.keys() == {"gone"}
    b.put(x, "gone", False)  # somebody wants it back, and has it still
    b.put(x, "name", "wieder da")
    assert a.meet(b.meet(box)).records[x].get("name") == "wieder da"


def test_what_was_deleted_is_nowhere_any_more() -> None:
    a, b = computers(1000, 2000)
    [x] = ids(3)
    address = {"kind": "http", "host": "p.example.com", "port": 1, "username": "u", "password": "hidden-word"}
    a.put(x, "endpoint", address, "proxy")
    box = b.meet(a.meet(empty()))
    assert b"hidden-word" in box.dump()
    b.put(x, "gone", True)
    end = a.meet(b.meet(box))
    assert all(b"hidden-word" not in book.dump() for book in (end, a.book, b.book))


def test_what_only_grows_is_kept_short_and_the_box_stays_readable() -> None:
    """Tags are fields, and one that was taken off leaves a mark."""
    a, b = computers(1000, 2000)
    [x] = ids(1)
    a.put(x, "tag:bleibt", True)
    for n in range(1000):
        a.put(x, f"tag:{n}", True)
        a.put(x, f"tag:{n}", False)
    a.put(x, "tag:neu", True)
    with pytest.raises(BookRefused):
        a.book.checked()  # as it is, no computer could open it again
    box = b.meet(a.meet(empty()))
    fields = box.records[x].fields
    assert len(fields) == KEPT_TAGS and fields["tag:neu"].v and not fields["tag:999"].v
    assert Book.load(box.checked()) == box
    b.put(x, "tag:noch eins", True)
    assert a.meet(b.meet(box)) == b.meet(a.book)


@pytest.mark.parametrize("name", ["", "tag:" + "x" * MAX_NAME])
def test_what_the_reader_refuses_does_not_leave(name: str) -> None:
    a, _ = computers(1000, 2000)
    a.put(ids(1)[0], name, True)
    with pytest.raises(BookRefused):
        a.book.checked()


def test_as_many_records_as_the_reader_takes() -> None:
    a, _ = computers(1000, 2000)
    for id in ids(*range(1, MAX_RECORDS + 2)):
        a.book.records[id] = Record(kind="pool", by=A)
    with pytest.raises(BookRefused):
        a.book.checked()
    a.book.records.popitem()
    assert a.book.checked()


def _any_change(rnd: random.Random, computer: Computer, things: list[uuid.UUID]) -> None:
    """To something it made or has heard of: every record is made by one computer."""
    makers = (A, B, C)
    known = [t for t in things if t in computer.book.records or makers[t.int // 4 % 3] == computer.id]
    id = rnd.choice(known)
    kind = ("account", "login", "proxy", "pool")[id.int % 4]
    values: dict[str, Callable[[], Any]] = {
        "name": lambda: rnd.choice(["x", "y", "", None]),
        "note": lambda: rnd.choice(["n1", "n2", ""]),
        "gone": lambda: rnd.random() < 0.3,
        "tag:rot": lambda: rnd.random() < 0.5,
        "endpoint": lambda: {
            "host": rnd.choice("ab"),
            "port": 1,
            "username": None,
            "password": rnd.choice("pq"),
        },
        "account": lambda: rnd.choice([t for t in things if t.int % 4 == 0]).hex,
        "provider": lambda: rnd.choice(["codex", "openai"]),
        "email": lambda: rnd.choice(["a@example.com", "A@example.com", "b@example.com", None]),
        "identity": lambda: rnd.choice(["i1", "i2", None]),
        "key": lambda: {"api_key": rnd.choice("kl")},
    }
    name = rnd.choice(list(values))
    computer.put(id, name, values[name](), kind)


@pytest.mark.parametrize("seed", range(60))
def test_all_come_to_the_same_whatever_happens(seed: int) -> None:
    """Three computers with clocks that go wrong change things at random and meet the box at random. When
    each has met it often enough, all have the same."""
    rnd = random.Random(seed)
    group = [Computer(id, empty(), lambda: rnd.randrange(1, 50)) for id in (A, B, C)]
    things = ids(*range(4, 28))
    box = empty()
    for _ in range(120):
        one = rnd.choice(group)
        if rnd.random() < 0.7:
            _any_change(rnd, one, things)
        else:
            box = one.meet(box)
    for _ in range(3):
        for one in group:
            box = one.meet(box)
    assert group[0].book.dump() != empty().dump()
    states = [json.loads(one.book.dump()) for one in group]
    assert states[0] == states[1] == states[2] == json.loads(box.dump())


@pytest.mark.parametrize("seed", range(20))
def test_order_and_repetition_do_not_matter(seed: int) -> None:
    rnd = random.Random(seed)
    first = Computer(A, empty(), lambda: 1)
    for id in ids(*range(4, 16)):
        first.put(id, "name", "x", ("account", "login", "proxy", "pool")[id.int % 4])
    group = [Computer(id, first.book, lambda: rnd.randrange(1, 50)) for id in (A, B, C)]
    for one in group:
        one.clock.seen(first.clock.last)
        for _ in range(40):
            _any_change(rnd, one, ids(*range(4, 16)))
    results = []
    for order in itertools.permutations(group):
        book = empty()
        for one in (*order, *order):
            merge(book, one.book)
        results.append(json.loads(book.dump()))
    assert all(r == results[0] for r in results)


def test_an_old_box_changes_nothing() -> None:
    a, b = computers(1000, 2000)
    [x] = ids(1)
    a.put(x, "name", "alt")
    old = b.meet(a.meet(empty()))
    b.put(x, "name", "neu")
    b.put(x, "gone", True)
    new = b.meet(old)
    before = b.book.dump()
    b.meet(old)
    assert b.book.dump() == before and new.records[x].gone


def test_fields_of_a_later_version_survive() -> None:
    a, _ = computers(1000, 2000)
    [x] = ids(1)
    theirs = empty()
    theirs.records[x] = Record(kind="skill", by=B)
    theirs.records[x].put("something_new", {"deep": [1, 2]}, Clock(B).now())
    assert a.meet(theirs).records[x].get("something_new") == {"deep": [1, 2]}


def _stamped(stamp: str) -> bytes:
    record = {"kind": "account", "by": str(B), "fields": {"name": ["x", stamp]}}
    return json.dumps({"salt": SALT, "records": {str(A): record}}).encode()


@pytest.mark.parametrize(
    ("data", "why"),
    [
        (b"", "damaged"),
        (b"[]", "damaged"),
        (b'{"version":2,"salt":"0123456789abcdef"}', "newer"),
        (b'{"version":1,"salt":"short"}', "damaged"),
        (b'{"version":1,"salt":"0123456789abcdef","records":{"x":{}}}', "damaged"),
        (_stamped("zz"), "damaged"),
        (_stamped("f" * 24), "damaged"),
    ],
)
def test_a_book_that_makes_no_sense_is_refused(data: bytes, why: str) -> None:
    with pytest.raises(BookRefused) as failed:
        Book.load(data)
    assert failed.value.why == why


# ---------------------------------------------------------------- the same thing twice


def _account(computer: Computer, account: uuid.UUID, login: uuid.UUID, name: str, **who: Any) -> None:
    computer.put(account, "name", name)
    computer.put(login, "account", account.hex, "login")
    for field, value in ({"provider": "codex"} | who).items():
        computer.put(login, field, value, "login")


def test_an_account_two_computers_added_becomes_one() -> None:
    a, b = computers(1000, 2000)
    one, two, first, second, web = ids(1, 2, 11, 12, 13)
    _account(a, two, second, "A 的", email="a@example.com")
    a.put(two, "note", "von A")
    _account(b, one, first, "B 的", email="A@Example.com", identity="i1")
    b.put(one, "note", "von B")
    b.put(web, "account", one.hex, "login")
    b.put(web, "provider", "chatgpt", "login")
    end = a.meet(b.meet(a.meet(empty())))
    assert [id for id, _ in end.living("account")] == [one] and end.resolve(two) == one
    record = end.records[one]
    assert record.get("name") == "B 的" and record.get("note") == "von B"
    assert record.get("other:note")["v"] == "von A"
    assert [id for id, _ in end.living("login")] == [first, web]
    assert end.records[first].get("identity") == "i1"
    assert end.records[two].fields.keys() == end.records[second].fields.keys() == {"same_as"}
    assert b.meet(end) == end


def test_a_change_to_the_folded_one_still_counts() -> None:
    a, b = computers(1000, 2000)
    one, two, first, second = ids(1, 2, 11, 12)
    _account(a, two, second, "A 的", identity="i1")
    box = a.meet(empty())
    _account(b, one, first, "B 的", identity="i1")
    a.clock.seen(b.clock.last)
    a.put(two, "color", "7")  # it has not heard of the other yet
    end = a.meet(b.meet(box))
    assert end.records[one].get("color") == "7"
    a.put(two, "gone", True)
    assert a.meet(b.meet(end)).records[one].gone


def test_what_was_settled_stays_settled() -> None:
    a, b = computers(1000, 2000)
    one, two, first, second = ids(1, 2, 11, 12)
    _account(a, two, second, "A 的", identity="i1")
    a.put(two, "note", "von A")
    _account(b, one, first, "B 的", identity="i1")
    b.put(one, "note", "von B")
    box = a.meet(b.meet(a.meet(empty())))
    assert box.records[one].get("other:note")["v"] == "von A"
    a.put(one, "other:note", None)
    box = b.meet(a.meet(box))
    b.put(one, "note", "später")  # knowing all of it
    box = a.meet(b.meet(box))
    assert box.records[one].get("note") == "später" and box.records[one].get("other:note") is None


def test_settling_one_does_not_hide_the_next() -> None:
    """B settles an old contradiction while A, away, writes something new."""
    a, b = computers(1000, 2000)
    [x] = ids(1)
    a.put(x, "note", "eins")
    a.put(x, "other:note", {"v": "null", "at": "0" * 24})
    box = b.meet(a.meet(empty()))
    a.put(x, "note", "von A")
    b.put(x, "note", "von B")
    b.put(x, "other:note", None)
    box = a.meet(b.meet(box))
    assert box.records[x].get("note") == "von B" and box.records[x].get("other:note")["v"] == "von A"
    assert b.meet(box) == box


def test_two_on_purpose_stay_two() -> None:
    a, b = computers(1000, 2000)
    one, two, three, x, y, z = ids(1, 2, 3, 11, 12, 13)
    _account(a, one, x, "主", provider="openai", digest="d")
    _account(a, two, y, "备", provider="openai", digest="d")
    box = b.meet(a.meet(empty()))
    _account(b, three, z, "再来", provider="openai", digest="d")
    b.put(three, "twin", True)
    box = a.meet(b.meet(box))
    assert [id for id, _ in box.living("account")] == [one, two, three]


@pytest.mark.parametrize(
    ("mine", "theirs"),
    [
        ({"identity": "i1", "email": "a@example.com"}, {"identity": "i2", "email": "a@example.com"}),
        ({"digest": "d1", "email": "a@example.com"}, {"digest": "d2", "email": "a@example.com"}),
        ({"digest": "d1"}, {"email": "a@example.com"}),
        ({"provider": "claude", "identity": "i1"}, {"identity": "i1"}),
        ({}, {}),
    ],
)
def test_what_is_not_the_same_stays_apart(mine: dict[str, str], theirs: dict[str, str]) -> None:
    a, b = computers(1000, 2000)
    one, two, first, second = ids(1, 2, 11, 12)
    _account(a, one, first, "A", **mine)
    _account(b, two, second, "B", **theirs)
    assert len(list(a.meet(b.meet(a.meet(empty()))).living("account"))) == 2


def test_the_same_proxy_is_one_and_keeps_both_passwords() -> None:
    a, b = computers(1000, 2000)
    one, two = ids(2, 6)
    address = {"kind": "socks5", "host": "proxy.example.com", "port": 1080, "username": "u"}
    a.put(one, "endpoint", {**address, "password": "alt"}, "proxy")
    b.put(two, "endpoint", {**address, "host": "Proxy.example.com", "password": "neu"}, "proxy")
    end = a.meet(b.meet(a.meet(empty())))
    assert [id for id, _ in end.living("proxy")] == [one]
    assert end.records[one].get("endpoint")["password"] == "neu"
    assert end.records[one].get("other:endpoint")["v"]["password"] == "alt"


def test_a_pointer_that_leads_nowhere_or_in_a_circle_does_no_harm() -> None:
    book = empty()
    one, two = ids(1, 2)
    for id, to in ((one, two.hex), (two, uuid.UUID(int=99).hex)):
        book.records[id] = Record(kind="account", by=A)
        book.records[id].put("same_as", to, Clock(A).now())
    settle(book)
    assert [id for id, _ in book.living("account")] == ids(1, 2)


def test_a_key_is_named_without_being_told() -> None:
    book, other = empty(), Book(salt="f" * 16)
    key = "sk-secret-0123456789"
    name = book.digest("openai", key)
    assert name == book.digest("openai", key) != book.digest("openai", key[:-1])
    assert name != other.digest("openai", key) and "secret" not in name


def test_a_long_list_is_far_from_the_limit() -> None:
    """500 accounts with everything filled in, and as many deleted ones."""
    a, _ = computers(1000, 2000)
    for n in range(1000):
        account, login = uuid.uuid4(), uuid.uuid4()
        _account(a, account, login, f"账号 {n}", email=f"person{n}@example.com", identity="0" * 32)
        a.put(account, "color", "h123")
        a.put(account, "note", "备注" * 60)
        a.put(account, "tag:工作", True)
        a.put(account, "proxy", uuid.uuid4().hex)
        for name in ("timezone", "locale", "geolocation", "webrtc", "local", "down", "ip", "country"):
            a.put(account, f"env:{name}", "Asia/Shanghai")
        if n % 2:
            a.put(account, "gone", True)
    size = len(alone(a.book.dump()))
    assert size < boxes.MAX_BOX / 2, size
