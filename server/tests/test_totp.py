"""One-time passwords and recovery codes (``core/totp.py``)."""

import base64
import uuid
from urllib.parse import parse_qs, urlsplit

import pytest

from thingprism.core import totp

RFC_KEY = b"12345678901234567890"


@pytest.mark.parametrize(
    ("unix_time", "expected"),
    [
        (59, "94287082"),
        (1111111109, "07081804"),
        (1111111111, "14050471"),
        (1234567890, "89005924"),
        (2000000000, "69279037"),
        (20000000000, "65353130"),
    ],
)
def test_rfc_6238_sha1_vectors(unix_time: int, expected: str) -> None:
    assert totp.hotp(RFC_KEY, unix_time // 30, digits=8) == expected


def test_rfc_4226_vectors() -> None:
    expected = [
        "755224",
        "287082",
        "359152",
        "969429",
        "338314",
        "254676",
        "287922",
        "162583",
        "399871",
        "520489",
    ]
    assert [totp.hotp(RFC_KEY, counter) for counter in range(10)] == expected


def test_codes_match_one_step_either_side_and_never_twice() -> None:
    secret = base64.b32encode(RFC_KEY).decode()
    now = 1234567890.0
    step = totp.step_at(now)

    assert totp.match(secret, totp.code_at(secret, step), after_step=0, now=now) == step
    assert totp.match(secret, totp.code_at(secret, step - 1), after_step=0, now=now) == step - 1
    assert totp.match(secret, totp.code_at(secret, step + 1), after_step=0, now=now) == step + 1
    assert totp.match(secret, totp.code_at(secret, step - 2), after_step=0, now=now) is None
    assert totp.match(secret, totp.code_at(secret, step + 2), after_step=0, now=now) is None
    # A code from a step already used (or an earlier one) is refused.
    assert totp.match(secret, totp.code_at(secret, step), after_step=step, now=now) is None
    assert totp.match(secret, totp.code_at(secret, step - 1), after_step=step, now=now) is None
    # Spaces typed in the middle are fine; anything else is not a code.
    code = totp.code_at(secret, step)
    assert totp.match(secret, f"{code[:3]} {code[3:]}", after_step=0, now=now) == step
    assert totp.match(secret, "12345", after_step=0, now=now) is None
    assert totp.match(secret, "abcdef", after_step=0, now=now) is None


def test_new_secrets_are_random_base32() -> None:
    first, second = totp.new_secret(), totp.new_secret()
    assert first != second
    assert len(base64.b32decode(first)) == 20


def test_provisioning_uri() -> None:
    uri = totp.provisioning_uri("JBSWY3DPEHPK3PXP", account="owner@example.com")
    parts = urlsplit(uri)
    assert (parts.scheme, parts.netloc, parts.path) == ("otpauth", "totp", "/ThingPrism:owner@example.com")
    query = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert query == {
        "secret": "JBSWY3DPEHPK3PXP",
        "issuer": "ThingPrism",
        "algorithm": "SHA1",
        "digits": "6",
        "period": "30",
    }


def test_recovery_codes() -> None:
    code = totp.new_recovery_code()
    assert len(code) == 19
    assert code.count("-") == 3
    normalized = code.replace("-", "")
    assert totp.normalize_recovery_code(code) == normalized
    # Typed in capitals, without dashes, with look-alike letters: still the same code.
    assert totp.normalize_recovery_code(" " + code.upper().replace("-", " ") + " ") == normalized
    assert totp.normalize_recovery_code("0o1i-lLab-cdef-ghjk") == "001111abcdefghjk"
    assert totp.normalize_recovery_code("too-short") is None
    assert totp.normalize_recovery_code("uuuu-uuuu-uuuu-uuuu") is None  # u is not in the alphabet
    user = uuid.uuid4()
    assert totp.recovery_digest(user, normalized) != totp.recovery_digest(uuid.uuid4(), normalized)
    assert len({totp.new_recovery_code() for _ in range(50)}) == 50
