"""The export file: what it looks like, and every way it can be wrong."""

import hashlib
import hmac
import struct

import pytest
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey, X25519PublicKey
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.argon2 import Argon2id

from thingprism.integrations import bundle
from thingprism.integrations.bundle import BundleError, Cost

PASSWORD = "correct horse 电池"
QUICK = Cost(memory_kib=1024, passes=1, lanes=1)
HEADER = 74

# Written by version 1. It has to stay readable for as long as there is a version 1.
STORED = bytes.fromhex(
    "895450580d0a1a0a0100000400000000010124638384dc4920e256336df6ef56abc4a2b60109a6fa4a63edc4363d99d1"
    "c88338239847402aee458a1d11d7a72121c3cde0a05fef08a50800000035532811ee0becc4bf0b04ddd7572a3cff896c"
    "ecfb37bc53358a2625054eb73abbb1166151181790bed1f51a6299b8355feb3cdf9bc0000000395a71098d94b84b74f7"
    "489343c83278ad5b9cf6993319df49d7192dd8b0897c10fdd8708121a53488575618793efd7b2803c96c335c4928de5b"
)
STORED_KEY = bytes.fromhex("9845587aa377526be3459e0c29c28f6891deabcee967c50afde4d7f6e1ef4050")


def _file(content: bytes = b'{"accounts":[]}', parts: tuple[bytes, ...] = ()) -> bytes:
    """The parts go in as they are: that they are sealed is not the file's business."""
    return bundle.finish(bundle.lock(bundle.create(PASSWORD, QUICK), content, len(parts)), parts)


def _why(data: bytes, password: str = PASSWORD) -> str:
    with pytest.raises(BundleError) as failed:
        bundle.read(data, password)
    return failed.value.reason.code


def _with_header(data: bytes, *, version: int = 1, cost: tuple[int, int, int] = (1024, 1, 1)) -> bytes:
    """Another header with a checksum that is right, as someone who knows the format would write it."""
    named = data[:8] + bytes([version]) + struct.pack(">IIB", *cost) + data[18:34]
    return named + hashlib.sha256(named).digest()[:8] + data[42:]


def test_what_goes_in_comes_out() -> None:
    parts = [b"first sign-in", b"", b"\0" * 100_000]
    found = bundle.read(_file(b"the list", tuple(parts)), PASSWORD)
    assert found.content == b"the list" and found.parts == parts
    assert bundle.read(bundle.write(bundle.create(PASSWORD, QUICK), b"alone"), PASSWORD).parts == []


def test_a_part_opens_only_with_its_own_key() -> None:
    private, public = bundle.new_pair()
    sealed = bundle.seal(public, b"refresh_token")
    assert b"refresh_token" not in sealed and sealed != bundle.seal(public, b"refresh_token")
    assert bundle.unseal(private, sealed) == b"refresh_token"
    other, _ = bundle.new_pair()
    changed = sealed[:40] + bytes([sealed[40] ^ 1]) + sealed[41:]
    for key, text in (
        (other, sealed),
        (private, changed),
        (private, sealed[:-1]),
        (private, b""),
        (private, public),
    ):
        with pytest.raises(BundleError) as failed:
            bundle.unseal(key, text)
        assert failed.value.reason.code == "bundle_damaged"


def test_a_part_is_standard_hpke() -> None:
    """A sealed part from before stays readable, worked out here from RFC 9180 with plain X25519 and HKDF."""
    private, sealed = STORED_KEY, bundle.read(STORED, PASSWORD).parts[0]
    assert bundle.unseal(private, sealed) == b"a sign-in"
    key = X25519PrivateKey.from_private_bytes(private)
    enc, ours = sealed[:32], key.public_key().public_bytes_raw()

    def extract(salt: bytes, suite: bytes, label: bytes, ikm: bytes) -> bytes:
        return hmac.digest(salt or b"\0" * 32, b"HPKE-v1" + suite + label + ikm, "sha256")

    def expand(prk: bytes, suite: bytes, label: bytes, info: bytes, length: int) -> bytes:
        text = length.to_bytes(2) + b"HPKE-v1" + suite + label + info + b"\x01"
        return hmac.digest(prk, text, "sha256")[:length]

    kem, suite = b"KEM\x00\x20", b"HPKE\x00\x20\x00\x01\x00\x02"
    shared = key.exchange(X25519PublicKey.from_public_bytes(enc))
    secret = expand(extract(b"", kem, b"eae_prk", shared), kem, b"shared_secret", enc + ours, 32)
    context = (
        b"\0"
        + extract(b"", suite, b"psk_id_hash", b"")
        + extract(b"", suite, b"info_hash", b"thingprism/tpx/1/part")
    )
    prk = extract(secret, suite, b"secret", b"")
    opened = AESGCM(expand(prk, suite, b"key", context, 32)).decrypt(
        expand(prk, suite, b"base_nonce", context, 12), sealed[32:], b""
    )
    assert opened == b"a sign-in"


def test_a_stored_file_stays_readable() -> None:
    found = bundle.read(STORED, PASSWORD)
    assert found.content == b'{"made":"by version 1"}'
    assert bundle.unseal(STORED_KEY, found.parts[0]) == b"a sign-in"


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
    assert STORED[HEADER + 4 + length + 4 :] == bundle.read(STORED, PASSWORD).parts[0]


def test_nothing_but_the_header_can_be_read() -> None:
    data = _file(b"account Codex abroad 203.0.113.88")
    for word in (b"account", b"Codex", b"203.0.113.88", PASSWORD.encode()):
        assert word not in data
    assert "Codex" not in repr(bundle.read(data, PASSWORD))
    assert "master" not in repr(bundle.create(PASSWORD, QUICK))
    assert _file() != _file()  # another salt and another nonce every time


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
    """Up to the parts, which carry a seal of their own."""
    data = _file(b"content")
    for at in range(len(data)):
        changed = data[:at] + bytes([data[at] ^ 0x01]) + data[at + 1 :]
        expected = "bundle_damaged"  # at 8 it is version 0 now; a higher one is a newer file
        if at < 8:
            expected = "bundle_not_ours"
        elif 42 <= at < HEADER:
            expected = "bundle_password_wrong"
        assert _why(changed) == expected, at


def test_parts_cannot_be_added_or_left_out() -> None:
    locked = bundle.lock(bundle.create(PASSWORD, QUICK), b"x", 2)
    data = bundle.finish(locked, [b"one", b"two"])
    assert bundle.read(data, PASSWORD).parts == [b"one", b"two"]
    assert _why(bundle.finish(locked, [b"one"])) == "bundle_damaged"
    assert _why(bundle.finish(locked, [b"one", b"two", b"three"])) == "bundle_damaged"
    assert _why(data + b"\0") == "bundle_damaged"
    assert _why(locked[:HEADER] + b"\xff\xff\xff\xff" + locked[HEADER + 4 :]) == "bundle_damaged"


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
    locked = bundle.lock(keys, b"x", 3)
    for work in (
        lambda: bundle.lock(keys, b"x" * 1000),
        lambda: bundle.lock(keys, b"x", 4),
        lambda: bundle.finish(locked, [b"y" * 1001]),
        lambda: bundle.finish(locked, [b"y" * 990] * 3),
    ):
        with pytest.raises(BundleError) as failed:
            work()
        assert failed.value.reason.code == "bundle_too_large"
    assert _why(b"\x89TPX\r\n\x1a\n" + b"\0" * 3000) == "bundle_too_large"


def test_a_password_worth_the_name() -> None:
    for password in ("", "1234567", "x" * 257):
        with pytest.raises(BundleError) as failed:
            bundle.create(password, QUICK)
        assert failed.value.reason.code == "bundle_password_length"
