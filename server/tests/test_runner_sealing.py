"""What one computer sends to another is opened by that one only, once, and for nothing else."""

import uuid

import pytest

from thingprism.runner import sealing
from thingprism.runner.sealing import NotForUs, Offers, seal

NUMBER = uuid.UUID("01a2b7cf-1b5a-744a-8a92-86e64661221f")
ABOUT = "conversation:codex:abc"


def test_the_target_opens_it_and_nobody_else() -> None:
    target, other = Offers(), Offers()
    key = target.offer(NUMBER)
    other.offer(NUMBER)
    sealed = seal(key, "你好, secret".encode(), ABOUT)
    assert b"secret" not in sealed and key not in sealed
    with pytest.raises(NotForUs):
        other.open(NUMBER, sealed, ABOUT)
    assert target.open(NUMBER, sealed, ABOUT).decode() == "你好, secret"
    with pytest.raises(NotForUs):
        target.open(NUMBER, sealed, ABOUT)  # once


def test_the_same_twice_looks_different() -> None:
    key = Offers().offer(NUMBER)
    assert seal(key, b"x", ABOUT) != seal(key, b"x", ABOUT)


@pytest.mark.parametrize("place", [0, 1, 20, 40, 50, -1])
def test_a_changed_byte_opens_nothing(place: int) -> None:
    target = Offers()
    sealed = bytearray(seal(target.offer(NUMBER), b"content", ABOUT))
    sealed[place] ^= 1
    with pytest.raises(NotForUs):
        target.open(NUMBER, bytes(sealed), ABOUT)


@pytest.mark.parametrize("wrong", [b"", b"\x01", b"\x01" * 40, b"\x02" * 100])
def test_nonsense_opens_nothing(wrong: bytes) -> None:
    target = Offers()
    target.offer(NUMBER)
    with pytest.raises(NotForUs):
        target.open(NUMBER, wrong, ABOUT)


def test_it_is_good_for_one_purpose_and_some_minutes(monkeypatch: pytest.MonkeyPatch) -> None:
    target = Offers()
    sealed = seal(target.offer(NUMBER), b"x", ABOUT)
    with pytest.raises(NotForUs):
        target.open(NUMBER, sealed, "sign-in:codex:abc")
    sealed = seal(target.offer(NUMBER), b"x", ABOUT)
    later = sealing.time.monotonic() + sealing.GOOD_FOR_SECONDS + 1
    monkeypatch.setattr(sealing.time, "monotonic", lambda: later)
    with pytest.raises(NotForUs):
        target.open(NUMBER, sealed, ABOUT)


def test_a_new_offer_takes_the_place_of_the_old_one() -> None:
    target = Offers()
    old = seal(target.offer(NUMBER), b"x", ABOUT)
    target.offer(NUMBER)
    with pytest.raises(NotForUs):
        target.open(NUMBER, old, ABOUT)


@pytest.mark.parametrize("key", [b"", b"short", bytes(32)])
def test_a_key_that_is_none_is_refused(key: bytes) -> None:
    with pytest.raises(NotForUs):
        seal(key, b"x", ABOUT)
