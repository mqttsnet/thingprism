"""The pause between the first and second step of signing in.

When the password (or Google, GitHub) checks out for a user with two-step sign-in, no session is
created. The browser gets a short-lived cookie sealed with the server's secret key, naming the
user and how they signed in; ``POST /api/auth/login/mfa`` with a code finishes the sign-in. The
cookie is ``HttpOnly`` and only sent to ``/api/auth/``. Unfinished sign-ins leave nothing behind.
"""

import json
import time
import uuid
from dataclasses import dataclass

from fastapi import Response

from thingprism.core.crypto import SecretBox, SecretUnreadable

COOKIE = "tp_mfa"
COOKIE_PATH = "/api/auth/"
CHALLENGE_SECONDS = 300
_CONTEXT = "mfa-challenge"


@dataclass(frozen=True, slots=True)
class Challenge:
    user_id: uuid.UUID
    method: str
    """How the first step was passed: ``password``, ``google`` or ``github``."""
    password: str
    """Which password the user had then (``service.password_mark``)."""
    expires: int

    @classmethod
    def new(cls, user_id: uuid.UUID, method: str, password: str) -> "Challenge":
        expires = int(time.time()) + CHALLENGE_SECONDS
        return cls(user_id=user_id, method=method, password=password, expires=expires)

    def seal(self, box: SecretBox) -> str:
        data = {
            "user_id": str(self.user_id),
            "method": self.method,
            "password": self.password,
            "expires": self.expires,
        }
        return box.seal(json.dumps(data, separators=(",", ":")), context=_CONTEXT)

    @classmethod
    def open(cls, box: SecretBox, value: str | None) -> "Challenge | None":
        """The challenge in the cookie, or ``None`` if it is missing, tampered with or expired."""
        if not value:
            return None
        try:
            data = json.loads(box.open(value, context=_CONTEXT))
            challenge = cls(
                user_id=uuid.UUID(data["user_id"]),
                method=str(data["method"]),
                password=str(data["password"]),
                expires=int(data["expires"]),
            )
        except (SecretUnreadable, ValueError, KeyError, TypeError):
            return None
        return challenge if challenge.expires > time.time() else None


def set_cookie(response: Response, challenge: Challenge, box: SecretBox, *, secure: bool) -> None:
    response.set_cookie(
        COOKIE,
        challenge.seal(box),
        max_age=CHALLENGE_SECONDS,
        httponly=True,
        samesite="lax",
        secure=secure,
        path=COOKIE_PATH,
    )


def clear_cookie(response: Response) -> None:
    response.delete_cookie(COOKIE, path=COOKIE_PATH)
