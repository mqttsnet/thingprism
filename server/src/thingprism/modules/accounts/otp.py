"""One-time codes of an account's own two-step sign-in (RFC 6238), so the code is at hand where it is
asked for. The secret is sealed like an API key and never leaves the server; only codes do.
"""

import base64
import binascii
import hashlib
import json
import struct
from collections.abc import Callable
from dataclasses import asdict, dataclass
from hmac import new as hmac_new
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

from thingprism.core.errors import AppError

_DIGESTS: dict[str, Callable[..., Any]] = {
    "SHA1": hashlib.sha1,
    "SHA256": hashlib.sha256,
    "SHA512": hashlib.sha512,
}


class InvalidOtp(AppError):
    status = 422
    code = "otp_invalid"


@dataclass(frozen=True, slots=True)
class Otp:
    secret: str
    """Base32 without spaces or padding."""
    digits: int = 6
    period: int = 30
    algorithm: str = "SHA1"

    def dump(self) -> str:
        return json.dumps(asdict(self))

    def address(self) -> str:
        """As in a QR code: what ``parse`` reads, on any other computer."""
        return "otpauth://totp/?" + urlencode(asdict(self))

    @classmethod
    def load(cls, text: str) -> "Otp":
        return cls(**json.loads(text))


def parse(text: str) -> Otp:
    """A secret as sites show it (base32, often in groups), or the ``otpauth://totp/…`` address of the
    QR code."""
    text = text.strip()
    if not text.lower().startswith("otpauth:"):
        return _checked(Otp(_base32(text)))
    parts = urlsplit(text)
    if parts.netloc.lower() != "totp":
        raise InvalidOtp("只支持按时间变化的验证码（TOTP）", code="otp_not_by_time")
    query = {k: v[0] for k, v in parse_qs(parts.query).items()}
    try:
        otp = Otp(
            _base32(query.get("secret", "")),
            digits=int(query.get("digits", 6)),
            period=int(query.get("period", 30)),
            algorithm=query.get("algorithm", "SHA1").upper().replace("-", ""),
        )
    except ValueError:
        raise InvalidOtp("二维码里的地址不完整，请重新复制", code="otp_link_incomplete") from None
    return _checked(otp)


def code(otp: Otp, now: float) -> tuple[str, int]:
    """The code at ``now`` (seconds since 1970) and how many seconds it stays valid."""
    step, elapsed = divmod(int(now), otp.period)
    mac = hmac_new(_key(otp.secret), struct.pack(">Q", step), _DIGESTS[otp.algorithm]).digest()
    offset = mac[-1] & 0x0F
    value = struct.unpack(">I", mac[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10**otp.digits).zfill(otp.digits), otp.period - elapsed


def _checked(otp: Otp) -> Otp:
    if otp.algorithm not in _DIGESTS or otp.digits not in (6, 7, 8) or not 10 <= otp.period <= 300:
        raise InvalidOtp("这个验证码的格式不常见，暂时不支持", code="otp_unusual")
    try:
        key = _key(otp.secret)
    except (binascii.Error, ValueError):
        key = b""
    if len(key) < 5:
        raise InvalidOtp("密钥不正确：只包含字母 A-Z 和数字 2-7，请整段复制")
    return otp


def _base32(text: str) -> str:
    return "".join(text.split()).replace("-", "").rstrip("=").upper()


def _key(secret: str) -> bytes:
    return base64.b32decode(secret + "=" * (-len(secret) % 8))
