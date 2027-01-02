"""The services with an API key that CC Switch has on this computer, for whoever wants to use them in
ThingPrism (``integrations/toolkit/cc_switch.py`` reads them).

First only what there is: names, addresses, and of each key the end that is shown to people. To tell which of
them the server has already, it sends a random number, and gets of every key a print made with that number: it
can compare prints of the keys it knows, and learns nothing of the others. Only the keys of those that
somebody has chosen are sent, sealed for the server's key of this one time (``sealing``), so that they are
readable neither in a message nor in a log.
"""

import base64
import hashlib
import hmac
import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field

from thingprism.core.crypto import key_hint
from thingprism.core.redact import hiding
from thingprism.integrations.providers.base import Provider
from thingprism.integrations.toolkit import cc_switch
from thingprism.integrations.toolkit.cc_switch import Service
from thingprism.integrations.toolkit.cc_switch_others import OTHERS

from .sealing import seal


class ServicesSpec(BaseModel):
    """``salt`` asks what there is; ``rows`` with the rest asks for the keys of these."""

    salt: str = Field(default="", max_length=100)
    rows: list[str] = Field(default_factory=list, max_length=cc_switch.MOST)
    number: UUID | None = None
    public_key: str = Field(default="", max_length=100)


def about(number: UUID) -> str:
    return f"services:{number}"


def key_print(salt: bytes, key: str) -> str:
    return hmac.new(salt, key.encode(), hashlib.sha256).hexdigest()


def told(home: Path, providers: Iterable[Provider], payload: Mapping[str, Any]) -> dict[str, Any]:
    spec = ServicesSpec.model_validate(payload)
    tools = {p.id: p.toolkit.services for p in providers if p.toolkit is not None and p.toolkit.services}
    found = cc_switch.services(home, tools, OTHERS)
    if found is None:
        return {"found": False}
    with hiding(*(service.kept.key for service in found if service.kept is not None)):
        if spec.number is None:
            salt = base64.b64decode(spec.salt)
            return {"found": True, "services": [_shown(service, salt) for service in found]}
        chosen = set(spec.rows)
        keys = {s.id: s.kept.key for s in found if s.id in chosen and s.kept is not None}
        whole = {
            "services": [_shown(s, b"") for s in found if s.id in keys],
            "keys": keys,
        }
        sealed = seal(base64.b64decode(spec.public_key), json.dumps(whole).encode(), about(spec.number))
        return {"found": True, "sealed": base64.b64encode(sealed).decode()}


def _shown(service: Service, salt: bytes) -> dict[str, Any]:
    kept = service.kept
    out: dict[str, Any] = {
        "id": service.id, "tool": service.tool, "name": service.name, "why": service.why,
        "own_proxy": service.own_proxy,
    }  # fmt: skip
    if kept is not None:
        out |= {"address": kept.address, "speaks": kept.speaks, "hint": key_hint(kept.key)}
        if salt:
            out["print"] = key_print(salt, kept.key)
    return out
