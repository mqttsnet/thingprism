"""Signing ThingPrism in at an MCP server that asks for it.

The page of the server opens in the user's browser and leads back to ``/api/toolkit/sign-in``. That may be
another browser than the one with this page, so it is not the cookie that tells who comes back, but the
``state``: a secret that only the opened page knows, good once and for ten minutes.
"""

import contextlib
import json
import threading
import time
import uuid
from dataclasses import dataclass, replace
from datetime import timedelta
from typing import Any
from urllib.parse import urlsplit

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.crypto import SecretBox, SecretUnreadable
from thingprism.core.db import utcnow
from thingprism.core.errors import AppError, Conflict
from thingprism.core.redact import hiding
from thingprism.core.schemas import Reason
from thingprism.core.trace import event
from thingprism.integrations.toolkit.probe import as_dict, probe
from thingprism.integrations.toolkit.servers import Server
from thingprism.integrations.toolkit.sign_in import (
    Place,
    Registration,
    SignIn,
    SignInFailed,
    Tokens,
    new_secret,
)
from thingprism.integrations.web import AddressRule

from .models import ToolkitItem, ToolkitSignIn
from .reasons import reason

GOOD_FOR = 600.0
RENEW_BEFORE = timedelta(minutes=2)
UNSAID = 3600
"""When the place does not say how long a token is good for, but gives us a way to renew it."""
MOST_PENDING = 200
BACK = "/api/toolkit/sign-in"


@dataclass(frozen=True, slots=True)
class _Pending:
    item_id: uuid.UUID
    user_id: uuid.UUID
    url: str
    place: Place
    us: Registration
    verifier: str
    back: str
    until: float


_pending: dict[str, _Pending] = {}
_lock = threading.Lock()
_renewing: dict[uuid.UUID, threading.Lock] = {}


_box: SecretBox | None = None
_rule = AddressRule()


def configure(*, box: SecretBox, addresses: AddressRule) -> None:
    """Called once when the app is made. ``addresses``: what this installation may reach."""
    global _box, _rule
    _box, _rule = box, addresses


def _sealing() -> SecretBox:
    if _box is None:  # pragma: no cover - configured when the app is made
        raise RuntimeError("modules.toolkit is not configured")
    return _box


def back_address(base: str) -> str:
    """Where the browser returns to. Servers accept only https, or this very computer."""
    parts = urlsplit(base)
    if parts.scheme != "https" and parts.hostname not in ("127.0.0.1", "localhost", "::1"):
        raise Conflict.because(reason("toolkit_sign_in_needs_address"))
    return f"{base.rstrip('/')}{BACK}"


# ------------------------------------------------------------------ signing in


def begin(row: ToolkitItem, server: dict[str, Any] | None, user_id: uuid.UUID, base: str) -> str:
    """The page to open. Asks the server where to sign in, so it can take a moment; call it without a
    transaction. ``server``: the complete entry."""
    if row.kind != "mcp" or (row.spec or {}).get("transport") == "stdio":
        raise Conflict.because(reason("toolkit_sign_in_local"))
    if server is None:
        raise Conflict.because(reason("toolkit_sign_in_not_here"))
    known = Server.from_dict(server)
    back = back_address(base)
    talk = SignIn(_rule)
    with hiding(*known.secrets.values()):
        try:
            place = talk.find(known.url, known.headers)
            us = talk.register(place, back)
        except SignInFailed as exc:
            raise AppError.because(reason(exc.code)) from None
    state, verifier = new_secret(), new_secret()
    now = time.monotonic()
    with _lock:
        for old in [s for s, one in _pending.items() if one.until < now or one.item_id == row.id]:
            del _pending[old]
        while len(_pending) >= MOST_PENDING:
            del _pending[next(iter(_pending))]
        _pending[state] = _Pending(row.id, user_id, known.url, place, us, verifier, back, now + GOOD_FOR)
    return talk.page(place, us, back, state, verifier)


def finish(
    factory: sessionmaker[Session], query: dict[str, str]
) -> tuple[uuid.UUID, uuid.UUID, Reason | None] | None:
    """What the browser brings back. The item, who signed in, and what went wrong; ``None``: nobody has
    asked for this (any more)."""
    with _lock:
        one = _pending.pop(query.get("state", ""), None)
    if one is None or one.until < time.monotonic():
        return None
    why = _redeem(factory, one, query)
    return one.item_id, one.user_id, why


def _redeem(factory: sessionmaker[Session], one: _Pending, query: dict[str, str]) -> Reason | None:
    issuer, code = query.get("iss"), query.get("code", "")
    if issuer is not None and issuer.rstrip("/") != one.place.issuer.rstrip("/"):
        return reason("mcp_sign_in_wrong")  # an answer meant for the sign-in at another place
    if not code:
        return reason("mcp_sign_in_refused")
    with hiding(code, one.verifier):
        try:
            tokens = SignIn(_rule).redeem(one.place, one.us, one.back, code, one.verifier)
        except SignInFailed as exc:
            return reason(exc.code)
    with factory.begin() as session:
        row = session.get(ToolkitItem, one.item_id)
        if row is None:
            return reason("mcp_sign_in_refused")  # removed meanwhile
        kept = session.get(ToolkitSignIn, one.item_id)
        if kept is None:
            kept = ToolkitSignIn(item_id=one.item_id, url="", place={}, secrets_sealed="")
            session.add(kept)
        kept.user_id, kept.url, kept.place = one.user_id, one.url, one.place.as_dict()
        _keep(kept, one.us, tokens)
        row.updated_at = utcnow()
    return None


def _keep(row: ToolkitSignIn, us: Registration, tokens: Tokens) -> None:
    secrets = {
        "client_id": us.client_id,
        "client_secret": us.client_secret,
        "access": tokens.access,
        "refresh": tokens.refresh,
    }
    row.secrets_sealed = _sealing().seal(json.dumps(secrets), context=_context(row.item_id))
    seconds = tokens.seconds or (UNSAID if tokens.refresh else None)
    row.good_until = utcnow() + timedelta(seconds=seconds) if seconds else None
    row.updated_at = utcnow()


def _context(item_id: uuid.UUID) -> str:
    return f"toolkit-sign-in:{item_id}"


def _open(row: ToolkitSignIn) -> dict[str, str] | None:
    try:
        return json.loads(_sealing().open(row.secrets_sealed, context=_context(row.item_id)))
    except (SecretUnreadable, ValueError):
        return None


# ------------------------------------------------------------------ using it


def signed_in(session: Session, item_ids: list[uuid.UUID]) -> set[uuid.UUID]:
    return set(session.scalars(select(ToolkitSignIn.item_id).where(ToolkitSignIn.item_id.in_(item_ids))))


def look(session: Session, item_id: uuid.UUID, server: Server) -> dict[str, Any] | None:
    """Which tools the server has for us, in the form of a computer's answer (``toolkit_scan``). We ask
    it ourselves, so that our token does not travel to a computer. ``None``: we are not signed in there."""
    complete = with_sign_in(session, item_id, server)
    if complete is server:
        return None
    session.commit()
    return look_from_here(complete)


def look_from_here(server: Server) -> dict[str, Any]:
    """One at an address, asked by this server instead of a computer: only where our rule for addresses
    lets us, so that nobody looks around in our network this way."""
    if server.transport == "stdio":
        raise ValueError("a program is started on a computer, never here")
    with hiding(*server.secrets.values()):
        found = as_dict(probe(server, addresses=_rule))
    problem, params = found.pop("problem"), found.pop("params")
    return found | {"reason": reason(problem, **params).model_dump() if problem else None}


def with_sign_in(session: Session, item_id: uuid.UUID, server: Server) -> Server:
    """The server with our token, renewed when it is about to end. Without a sign-in, or when it cannot be
    renewed, the server as it is: it then says itself that it wants one. May commit and wait."""
    row = session.get(ToolkitSignIn, item_id)
    if row is None or row.url != server.url:
        return server  # the token is for the address it was given for, and goes nowhere else
    if row.good_until is not None and row.good_until < utcnow() + RENEW_BEFORE:
        session.commit()
        _renew(session, item_id)
        row = session.get(ToolkitSignIn, item_id, populate_existing=True)
    known = _open(row) if row is not None else None
    if known is None:
        return server
    headers = {name: value for name, value in server.headers.items() if name.lower() != "authorization"}
    return replace(server, headers=headers | {"Authorization": f"Bearer {known['access']}"})


def _renew(session: Session, item_id: uuid.UUID) -> None:
    """One at a time: most places take the old one back when they hand out a new one, so two at once would
    end the sign-in."""
    with _lock:
        lock = _renewing.setdefault(item_id, threading.Lock())
    with lock:
        row = session.get(ToolkitSignIn, item_id, populate_existing=True)
        if row is None or row.good_until is None or row.good_until >= utcnow() + RENEW_BEFORE:
            session.commit()
            return  # somebody else has done it
        known, place = _open(row), Place(**row.place)
        session.commit()
        if known is None or not known["refresh"]:
            return
        us = Registration(known["client_id"], known["client_secret"])
        with hiding(known["access"], known["refresh"]):
            try:
                tokens = SignIn(_rule).renew(place, us, known["refresh"])
            except SignInFailed as exc:
                _tell(session, item_id, exc.code)
                return
        row = session.get(ToolkitSignIn, item_id, populate_existing=True)
        if row is not None:
            _keep(row, us, tokens)
        session.commit()


def _tell(session: Session, item_id: uuid.UUID, code: str) -> None:
    item = session.get(ToolkitItem, item_id)
    if item is None:
        return
    if code == "mcp_sign_in_refused":  # it has ended there: only a person can begin a new one
        session.delete(session.get_one(ToolkitSignIn, item_id))
        item.status_reason = reason("mcp_needs_login")
    event(
        "toolkit.sign_in_ended",
        f"「{item.name}」的登录没有续上",
        level="warn",
        workspace_id=item.workspace_id,
        refs={"toolkit_item_id": item.id},
        params={"name": item.name},
        reason=reason(code),
    )
    session.commit()


def end(session: Session, item_id: uuid.UUID) -> None:
    """Forget it here at once, and take it back there if the place allows that."""
    row = session.get(ToolkitSignIn, item_id)
    if row is None:
        return
    known, place = _open(row), Place(**row.place)
    session.delete(row)
    session.commit()
    if known is None:
        return
    us = Registration(known["client_id"], known["client_secret"])
    # When that fails it ends by itself in time, and here it is forgotten already.
    with hiding(known["access"], known["refresh"]), contextlib.suppress(SignInFailed):
        SignIn(_rule).end(place, us, known["refresh"] or known["access"])
