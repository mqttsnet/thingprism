"""The export file: what it looks like, and every way it can be wrong."""

import hashlib
import hmac
import struct

import pytest
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

from thingprism.integrations import bundle
from thingprism.integrations.bundle import BundleError, Cost

PASSWORD = "correct horse 电池"
QUICK = Cost(memory_kib=1024, passes=1, lanes=1)
HEADER = 74

# Written by version 1. It has to stay readable for as long as there is a version 1.
STORED = bytes.fromhex(
    "895450580d0a1a0a0100000400000000010154dad694b42f1653c61b6cc20108d14c8646869af1823cbd7080289616d7"
    "eea369b25cd195bf22090b658b2e0ae693ce6ff4a58d072a206b000000354b60f277834e5dd2c7b865b439fd3de4b327"
    "f08a554467a84f3a8bc254228a185b60dfd634b57b4bcb9feddea7d02532635e50494e00000025cfab0719dcd514a007"
    "a5bdbada8c13882af776e6d44023ffa0c297213dab15aca28e5783b4"
)


def _file(content: bytes = b'{"accounts":[]}', parts: tuple[bytes, ...] = ()) -> bytes:
    keys = bundle.create(PASSWORD, QUICK)
    sealed = [bundle.seal(keys.part(i), p) for i, p in enumerate(parts, start=1)]
    return bundle.write(keys, content, sealed)


def _why(data: bytes, password: str = PASSWORD) -> str:
    with pytest.raises(BundleError) as failed:
        bundle.read(data, password)
    return failed.value.reason.code


def _with_header(data: bytes, *, version: int = 1, cost: tuple[int, int, int] = (1024, 1, 1)) -> bytes:
    """Another header with a checksum that is right, as someone who knows the format would write it."""
    named = data[:8] + bytes([version]) + struct.pack(">IIB", *cost) + data[18:34]
    return named + hashlib.sha256(named).digest()[:8] + data[42:]


def test_what_goes_in_comes_out() -> None:
    data = _file(b"the list", (b"first sign-in", b"", b"\0" * 100_000))
    found = bundle.read(data, PASSWORD)
    assert found.content == b"the list"
    opened = [bundle.unseal(found.keys.part(i), p) for i, p in enumerate(found.parts, start=1)]
    assert opened == [b"first sign-in", b"", b"\0" * 100_000]


def test_a_stored_file_stays_readable() -> None:
    found = bundle.read(STORED, PASSWORD)
    assert found.content == b'{"made":"by version 1"}'
    assert bundle.unseal(found.keys.part(1), found.parts[0]) == b"a sign-in"


def test_the_keys_are_what_the_description_says() -> None:
    """Worked out a second time from the module's docstring, with another Argon2 and a plain HKDF."""
    salt = STORED[18:34]
    assert STORED[:18] == b"\x89TPX\r\n\x1a\n" + b"\x01" + struct.pack(">IIB", 1024, 1, 1)
    assert STORED[34:42] == hashlib.sha256(STORED[:34]).digest()[:8]
    master = Argon2id(salt=salt, length=32, iterations=1, lanes=1, memory_cost=1024).derive(PASSWORD.encode())
    extracted = hmac.digest(hashlib.sha256(STORED[:34]).digest(), master, "sha256")

    def derive(purpose: bytes) -> bytes:
        return hmac.digest(extracted, b"thingprism/tpx/1/" + purpose + b"\x01", "sha256")

    assert STORED[42:HEADER] == derive(b"check")
    length = int.from_bytes(STORED[HEADER : HEADER + 4])
    section = STORED[HEADER + 4 : HEADER + 4 + length]
    text = AESGCM(derive(b"content")).decrypt(section[:12], section[12:], None)
    assert text == b"\x00\x01" + b'{"made":"by version 1"}'
    part = STORED[HEADER + 4 + length + 4 :]
    assert AESGCM(derive(b"part/1")).decrypt(part[:12], part[12:], None) == b"a sign-in"


def test_nothing_but_the_header_can_be_read() -> None:
    data = _file(b"account Codex abroad 203.0.113.88", (b"refresh_token",))
    for word in (b"account", b"Codex", b"203.0.113.88", b"refresh_token", PASSWORD.encode()):
        assert word not in data
    assert "master" not in repr(bundle.read(data, PASSWORD)) and "Codex" not in repr(
        bundle.read(data, PASSWORD)
    )
    assert _file() != _file()  # another salt and other nonces every time


def test_a_wrong_password_is_not_a_damaged_file() -> None:
    data = _file()
    assert _why(data, "correct horse 电瓶") == "bundle_password_wrong"
    assert _why(data, "") == "bundle_password_wrong"
    assert _why(data, "x" * 10_000) == "bundle_password_wrong"


def test_the_same_password_from_another_keyboard() -> None:
    keys = bundle.create("Café-Größe", QUICK)
    assert bundle.read(bundle.write(keys, b"ok"), "Cafe\u0301-Gro\u0308ße").content == b"ok"


def test_cut_anywhere() -> None:
    data = _file(b"content", (b"one", b"two"))
    assert {_why(data[:n]) for n in range(8)} == {"bundle_not_ours"}
    # Every length after that, with the sections cut in the middle and exactly between two of them.
    assert {_why(data[:n]) for n in range(8, len(data))} == {"bundle_damaged"}


def test_changed_anywhere() -> None:
    data = _file(b"content", (b"one",))
    for at in range(len(data)):
        changed = data[:at] + bytes([data[at] ^ 0x01]) + data[at + 1 :]
        try:
            found = bundle.read(changed, PASSWORD)
            bundle.unseal(found.keys.part(1), found.parts[0])
        except BundleError as failed:
            expected = {"bundle_damaged"}
            if at < 8:
                expected = {"bundle_not_ours"}
            elif at == 8:
                expected = {"bundle_damaged"}  # version 0; a higher one is a newer file
            elif 42 <= at < HEADER:
                expected = {"bundle_password_wrong"}
            assert failed.reason.code in expected, at
        else:
            pytest.fail(f"byte {at} was changed and nobody noticed")


def test_parts_cannot_be_moved_added_or_left_out() -> None:
    keys = bundle.create(PASSWORD, QUICK)
    one, two = bundle.seal(keys.part(1), b"one"), bundle.seal(keys.part(2), b"two")
    data = bundle.write(keys, b"x", [one, two])
    pieces = [len(p).to_bytes(4) + p for p in (one, two)]
    start = data[: -sum(map(len, pieces))]

    found = bundle.read(start + pieces[1] + pieces[0], PASSWORD)
    with pytest.raises(BundleError):
        bundle.unseal(found.keys.part(1), found.parts[0])
    assert _why(start + pieces[0]) == "bundle_damaged"
    assert _why(data + pieces[0]) == "bundle_damaged"
    assert _why(data + b"\0") == "bundle_damaged"
    assert _why(start[:HEADER] + b"\xff\xff\xff\xff" + start[HEADER + 4 :]) == "bundle_damaged"

    other = bundle.create(PASSWORD, QUICK)
    with pytest.raises(BundleError):  # a part of another file with the same password
        bundle.unseal(other.part(1), one)


def test_other_files_and_newer_ones() -> None:
    assert (
        _why(b"")
        == _why(b"PK\x03\x04 a zip")
        == _why(b"\x89PNG\r\n\x1a\n" + b"\0" * 100)
        == "bundle_not_ours"
    )
    data = _file()
    assert _why(_with_header(data, version=2)) == "bundle_newer"
    assert _why(data[:8] + b"\x02 and anything") == "bundle_newer"  # its header may look different
    assert _why(_with_header(data, version=0)) == "bundle_damaged"


@pytest.mark.parametrize(
    ("cost", "code"),
    [
        ((4 * 1024 * 1024, 1, 1), "bundle_too_costly"),
        ((0xFFFFFFFF, 0xFFFFFFFF, 255), "bundle_too_costly"),
        ((1024, 1_000_000, 1), "bundle_too_costly"),
        ((512 * 1024, 5, 4), "bundle_too_costly"),
        ((1024, 1, 17), "bundle_too_costly"),
        ((0, 1, 1), "bundle_damaged"),
        ((1024, 0, 1), "bundle_damaged"),
        ((1024, 1, 0), "bundle_damaged"),
        ((31, 1, 4), "bundle_damaged"),
        ((2048, 1, 1), "bundle_password_wrong"),
    ],
)
def test_what_a_file_may_cost_is_limited_before_any_work(
    cost: tuple[int, int, int], code: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    data = _with_header(_file(), cost=cost)
    if code != "bundle_password_wrong":
        monkeypatch.setattr(bundle, "hash_secret_raw", lambda *_a: pytest.fail("the work was begun"))
    assert _why(data) == code


def test_the_usual_cost_passes_its_own_limits() -> None:
    assert Cost().refused() is None
    assert Cost().memory_kib >= 64 * 1024 and Cost().passes >= 3


def test_too_much_for_one_file(monkeypatch: pytest.MonkeyPatch) -> None:
    keys = bundle.create(PASSWORD, QUICK)
    monkeypatch.setattr(bundle, "MAX_SECTION", 1000)
    monkeypatch.setattr(bundle, "MAX_FILE", 3000)
    monkeypatch.setattr(bundle, "MAX_PARTS", 3)
    for content, parts in ((b"x" * 1000, []), (b"x", [b"y" * 900] * 4), (b"x", [b"y" * 990] * 3)):
        with pytest.raises(BundleError) as failed:
            bundle.write(keys, content, parts)
        assert failed.value.reason.code == "bundle_too_large"
    assert _why(b"\x89TPX\r\n\x1a\n" + b"\0" * 3000) == "bundle_too_large"


def test_a_password_worth_the_name() -> None:
    for password in ("", "1234567", "x" * 257):
        with pytest.raises(BundleError) as failed:
            bundle.create(password, QUICK)
        assert failed.value.reason.code == "bundle_password_length"
