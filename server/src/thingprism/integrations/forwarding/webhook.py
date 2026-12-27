"""Any address that takes JSON: ``{"source", "kind", "title", "at"}``.

With a secret the receiver can check who has sent it: ``X-ThingPrism-Signature: t=<seconds>,v1=<hex>``,
where the hex is HMAC-SHA256 of ``<seconds>.<body>`` with the secret as its key.
"""

import hashlib
import hmac
import json

from thingprism.core.db import utcnow

from .base import Notice, Place, Post, Target


class Webhook(Place):
    id = "webhook"
    name = "Webhook"
    has_secret = True

    def post(self, target: Target, notice: Notice) -> Post:
        body = {
            "source": "thingprism",
            "kind": notice.kind,
            "title": notice.title,
            "at": notice.at.isoformat(),
        }
        return Post(target.address, body, signature(target.secret, body) if target.secret else {})


def signature(secret: str, body: dict[str, str], seconds: int | None = None) -> dict[str, str]:
    seconds = int(utcnow().timestamp()) if seconds is None else seconds
    signed = f"{seconds}.".encode() + encoded(body)
    digest = hmac.new(secret.encode(), signed, hashlib.sha256).hexdigest()
    return {"X-ThingPrism-Signature": f"t={seconds},v1={digest}"}


def encoded(body: dict[str, str]) -> bytes:
    """Exactly the bytes that are sent, or the signature would be worth nothing."""
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode()


PLACE = Webhook()
