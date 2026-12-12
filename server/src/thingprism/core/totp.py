"""Second factors for signing in: time-based one-time passwords (RFC 6238) and recovery codes.

Codes are the ones authenticator apps show: HMAC-SHA1, six digits, a new one every 30 seconds.
One step of clock drift either way is accepted. A code is accepted only for a step later than the
last one used, so a code that has been seen cannot be used again.

Recovery codes carry 80 random bits. Only their SHA-256 digests are stored, without a key, so they
keep working when the server's secret key changes (when the authenticator secret, which is sealed,
cannot be read any more).
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
import uuid
from urllib.parse import quote, urlencode

DIGITS = 6
PERIOD = 30
WINDOW = 1
"""Steps accepted before and after the current one."""
ISSUER = "ThingPrism"

RECOVERY_ALPHABET = "0123456789abcdefghjkmnpqrstvwxyz"
"""Crockford base32 in lower case: no i, l, o or u."""
RECOVERY_LENGTH = 16
RECOVERY_CODES = 10


def new_secret() -> str:
    """A random 160-bit secret in base32, as authenticator apps expect it."""
    return base64.b32encode(secrets.token_bytes(20)).decode()


def hotp(key: bytes, counter: int, *, digits: int = DIGITS) -> str:
    """RFC 4226 one-time password for ``counter``."""
    mac = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    value = struct.unpack(">I", mac[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10**digits).zfill(digits)


def step_at(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // PERIOD)


def code_at(secret: str, step: int) -> str:
    return hotp(_key(secret), step)


def match(secret: str, code: str, *, after_step: int, now: float | None = None) -> int | None:
    """The step ``code`` belongs to, if it is valid now and later than ``after_step``."""
    code = "".join(code.split())
    if len(code) != DIGITS or not code.isdigit():
        return None
    key = _key(secret)
    current = step_at(now)
    for step in range(current - WINDOW, current + WINDOW + 1):
        if step > after_step and hmac.compare_digest(hotp(key, step), code):
            return step
    return None


def provisioning_uri(secret: str, *, account: str, issuer: str = ISSUER) -> str:
    """The ``otpauth://`` address an authenticator app reads from a QR code."""
    label = quote(f"{issuer}:{account}", safe="@:")
    query = urlencode(
        {"secret": secret, "issuer": issuer, "algorithm": "SHA1", "digits": DIGITS, "period": PERIOD}
    )
    return f"otpauth://totp/{label}?{query}"


def is_totp_code(code: str) -> bool:
    code = "".join(code.split())
    return len(code) == DIGITS and code.isdigit()


def new_recovery_code() -> str:
    raw = "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(RECOVERY_LENGTH))
    return "-".join(raw[i : i + 4] for i in range(0, RECOVERY_LENGTH, 4))


def normalize_recovery_code(code: str) -> str | None:
    """The code without separators, read the way Crockford base32 reads ambiguous letters."""
    cleaned = "".join(code.split()).replace("-", "").lower()
    cleaned = cleaned.translate(str.maketrans({"i": "1", "l": "1", "o": "0"}))
    if len(cleaned) != RECOVERY_LENGTH or any(c not in RECOVERY_ALPHABET for c in cleaned):
        return None
    return cleaned


def recovery_digest(user_id: uuid.UUID, normalized: str) -> str:
    return hashlib.sha256(f"recovery:{user_id}:{normalized}".encode()).hexdigest()


def _key(secret: str) -> bytes:
    secret = secret.strip().replace(" ", "").upper()
    return base64.b32decode(secret + "=" * (-len(secret) % 8))
