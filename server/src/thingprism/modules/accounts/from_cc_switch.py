"""Services with an API key that somebody has saved in CC Switch, taken over as accounts of theirs here.

Only from a computer of one's own: whoever may use somebody else's does not read what they have saved. First
the page shows what is there, without any key: this server gets a print of each to tell which it has already.
The keys of those that somebody has chosen come sealed for it (``runner/kept_services.py``).

CC Switch has a service once for every tool that uses it. Here it is one account: of the vendor whose own
address it has, or else a service of one's own with that address and the interfaces it was used with.
"""

import base64
import binascii
import contextlib
import json
import re
import secrets
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.errors import AppError, BadGateway
from thingprism.core.reasons import reason, register_reasons
from thingprism.core.redact import hiding
from thingprism.core.schemas import Reason
from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.providers.base import LoginMethod, Provider, ProviderKind
from thingprism.integrations.providers.registry import registry
from thingprism.modules.audit import service as audit
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.service import Device
from thingprism.modules.proxies import service as proxies
from thingprism.modules.workspace import service as workspace
from thingprism.modules.workspace.service import WorkspaceContext
from thingprism.runner.kept_services import about, key_print
from thingprism.runner.protocol import Kind
from thingprism.runner.sealing import NotForUs, Offers

from . import service
from .schemas import CcSwitchFound, CcSwitchService, CcSwitchSkipped, CcSwitchTaken

register_reasons(
    {
        "cc_switch_sign_in": "这是订阅账号的登录，不是 API Key，不能搬。请在「添加账号」里登录一次",
        "cc_switch_no_key": "里面没有保存 API Key",
        "cc_switch_other_format": "它的接口格式这里还不能用",
        "cc_switch_other_tool": "它是给这里还不认识的工具用的",
        "cc_switch_ours": "它就是 ThingPrism 自己的网关",
        "cc_switch_only_there": "这个地址只有「{name}」自己能连上",
        "cc_switch_changed": "它在 CC Switch 里已经改了或删了，请重新打开这个窗口再选",
    }
)
_offers = Offers()
_ENDING = re.compile(r"(?:/chat/completions|/responses|/messages)?/*$")
_VERSION = re.compile(r"/v\d+[a-z]*$")
TOGETHER: tuple[Protocol, ...] = ("chat", "messages", "responses")
"""What one account of a service of one's own can speak at once (``auto``)."""


class _Told(BaseModel):
    """A row as the computer tells it. What it says is checked like anything that comes from outside."""

    id: str = Field(max_length=300)
    tool: str | None = Field(default=None, max_length=40)
    name: str = Field(default="", max_length=80)
    why: str = Field(default="", max_length=48)
    own_proxy: bool = False
    address: str = Field(default="", max_length=2048)
    speaks: Protocol | None = None
    hint: str = Field(default="", max_length=16)
    print: str = Field(default="", max_length=64)


@dataclass(slots=True)
class _One:
    """What becomes one account."""

    provider: Provider
    base_url: str | None
    rows: list[_Told]
    speaks: set[Protocol] = field(default_factory=set)


def look(session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, box: SecretBox) -> CcSwitchFound:
    """What is there, for somebody to choose from."""
    device = devices.require_own(session, ctx, device_id)
    salt = secrets.token_bytes(32)
    answer = _ask(session, ctx, device_id, {"salt": base64.b64encode(salt).decode()})
    if answer is None:
        return CcSwitchFound(found=False, services=[], left_out=[])
    ones, left_out = _sorted_out(_rows(answer.get("services")), device)
    known = _known(session, ctx, box, salt)
    return CcSwitchFound(
        found=True,
        services=[
            CcSwitchService(
                rows=[row.id for row in one.rows],
                name=one.rows[0].name,
                provider=one.provider.id,
                base_url=one.base_url,
                speaks=sorted(one.speaks),
                key_hint=one.rows[0].hint,
                tools=list(dict.fromkeys(row.tool for row in one.rows if row.tool)),
                own_proxy=any(row.own_proxy for row in one.rows),
                known=_is_known(one, known),
            )
            for one in ones
        ],
        left_out=left_out,
    )


def take(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, rows: list[str], box: SecretBox
) -> CcSwitchTaken:
    """Add what was chosen. One that is there already is not added twice. The keys are tried afterwards, in
    the background."""
    device = devices.require_own(session, ctx, device_id)
    number, wanted = uuid.uuid4(), dict.fromkeys(rows)
    public_key = base64.b64encode(_offers.offer(number)).decode()
    what = {"rows": list(wanted), "number": str(number), "public_key": public_key}
    answer = _ask(session, ctx, device_id, what) or {}
    found, keys = _opened(answer.get("sealed"), number)
    with hiding(*keys.values()):
        created, skipped = _add(session, ctx, device, found, keys, box)
        if any(row not in keys for row in wanted):
            skipped.append(CcSwitchSkipped(name="", reason=reason("cc_switch_changed")))
        session.flush()
        if created:
            details = {"count": len(created), "from": "CC Switch"}
            audit.record(session, ctx, "account.imported", target_type="account", details=details)
        return CcSwitchTaken(
            created=[service.account_out(session, ctx, account) for account in created], skipped=skipped
        )


def _add(
    session: Session,
    ctx: WorkspaceContext,
    device: Device,
    found: list[_Told],
    keys: dict[str, str],
    box: SecretBox,
) -> tuple[list[service.Account], list[CcSwitchSkipped]]:
    workspace.hold(session, ctx.workspace_id)  # of two at the same moment the second sees what the first has
    salt = secrets.token_bytes(32)
    known, proxy_id = _known(session, ctx, box, salt), proxies.default_proxy(session, ctx.workspace_id)
    for row in found:
        row.print = key_print(salt, keys[row.id])
    ones, skipped = _sorted_out(found, device)
    created: list[service.Account] = []
    for one in ones:
        name = one.rows[0].name
        if _is_known(one, known):
            skipped.append(CcSwitchSkipped(name=name, reason=reason("import_twice")))
            continue
        try:
            with session.begin_nested():
                account = service.add(
                    session, ctx, one.provider, method=LoginMethod.API_KEY, name=name, proxy_id=proxy_id
                )
                account.base_url = one.base_url
                if one.base_url is not None:
                    speaks = "auto" if len(one.speaks) > 1 else min(one.speaks)
                    account.options = service.checked_options(one.provider, {"speaks": speaks})
                service.keep_key(box, account, keys[one.rows[0].id])
        except AppError as exc:
            why = Reason(code=exc.code, text=exc.message, params=exc.params)
            skipped.append(CcSwitchSkipped(name=name, reason=why))
            continue
        created.append(account)
    return created, skipped


# ------------------------------------------------------------------ the computer


def _ask(
    session: Session, ctx: WorkspaceContext, device_id: uuid.UUID, what: dict[str, Any]
) -> dict[str, Any] | None:
    """``None``: CC Switch is not there, or ThingPrism there is of an earlier version and does not know it."""
    answer = devices.ask(session, device_id, Kind.TOOLKIT_SCAN, {"cc_switch": what}, by=ctx.user.id)
    told = answer.get("cc_switch")
    return told if isinstance(told, dict) and told.get("found") is True else None


def _rows(told: Any) -> list[_Told]:
    found: list[_Told] = []
    for each in told if isinstance(told, list) else ():
        with contextlib.suppress(ValidationError):
            found.append(_Told.model_validate(each))
    return found


def _opened(sealed: Any, number: uuid.UUID) -> tuple[list[_Told], dict[str, str]]:
    if not isinstance(sealed, str):
        return [], {}
    try:
        whole = json.loads(_offers.open(number, base64.b64decode(sealed), about(number)))
        keys = {str(id): str(key) for id, key in whole["keys"].items()}
        rows = [row for row in _rows(whole["services"]) if keys.get(row.id)]
    except (NotForUs, binascii.Error, ValueError, KeyError, TypeError, AttributeError):
        raise BadGateway.because(reason("computer_error")) from None
    return rows, keys


# ------------------------------------------------------------------ what becomes of it


def _sorted_out(rows: Iterable[_Told], device: Device) -> tuple[list[_One], list[CcSwitchSkipped]]:
    """The accounts to be, in their order, and what is left out with the reason."""
    ones: dict[tuple[str, ...], _One] = {}
    left_out: list[CcSwitchSkipped] = []
    for row in rows:
        try:
            if row.speaks is None or not row.address:
                raise AppError.because(_why(row.why))
            provider, base_url = _whose(row.address, row.speaks)
            if base_url is not None and device.kind != "embedded" and _is_loopback(base_url):
                raise AppError.because(reason("cc_switch_only_there", name=device.label))
        except AppError as exc:
            why = Reason(code=exc.code, text=exc.message, params=exc.params)
            left_out.append(CcSwitchSkipped(name=row.name, reason=why))
            continue
        key = (row.print, provider.id)
        if base_url is not None:
            key = (*key, _root(base_url), "together" if row.speaks in TOGETHER else row.speaks)
        one = ones.setdefault(key, _One(provider, base_url, []))
        one.rows.append(row)
        one.speaks.add(row.speaks)
        if base_url is not None and one.base_url is not None:
            one.base_url = max(one.base_url, base_url, key=len)  # the one that names the version, if any does
    return list(ones.values()), left_out


def _why(code: str) -> Reason:
    try:
        return reason(code)
    except (KeyError, ValueError, TypeError):  # of a later version
        return reason("cc_switch_no_key")


def _whose(address: str, speaks: Protocol) -> tuple[Provider, str | None]:
    """The vendor whose own address it is, or a service of one's own with this address. Another path at the
    same vendor is not the same: plans for programming have one of their own, and speak what they speak."""
    checked = service.address(_ENDING.sub("", address.strip()))
    if checked is None:
        raise AppError.because(reason("base_url_invalid"))
    vendors = [p for p in registry.all() if p.descriptor.kind == ProviderKind.API and p.gateway is not None]
    host = (urlsplit(checked).hostname or "").lower()
    for vendor in vendors:
        own = vendor.gateway.addresses if vendor.gateway is not None else {}
        if host in vendor.hosts and speaks in own and _root(checked) in {_root(url) for url in own.values()}:
            return vendor, None
    return [p for p in vendors if p.descriptor.needs_base_url][-1], checked


def _root(address: str) -> str:
    """Without what people write or leave out: the version and the path of one interface."""
    parts = urlsplit(address)
    path = _VERSION.sub("", _ENDING.sub("", parts.path))
    return f"{parts.netloc.lower()}{path}"


def _is_loopback(address: str) -> bool:
    host = (urlsplit(address).hostname or "").lower()
    return host in ("localhost", "::1") or host.startswith("127.")


def _host_of(provider: Provider, base_url: str | None) -> str:
    return urlsplit(base_url).netloc.lower() if base_url else next(iter(provider.hosts), "")


Known = dict[tuple[str, str], set[Protocol]]
"""The print of a key and the host it is for -> what is spoken with it already."""


def _known(session: Session, ctx: WorkspaceContext, box: SecretBox, salt: bytes) -> Known:
    """The keys that are here already. One that cannot be opened any more is nobody's double."""
    found: Known = {}
    for row in service.every_login(session, ctx):
        provider = registry.get(row.provider)
        if row.kind != ProviderKind.API or row.secret_sealed is None or provider is None:
            continue
        with contextlib.suppress(AppError):
            key = service.secret(session, box, row.id)
            spoken = provider.gateway.configured(row.options).addresses if provider.gateway else {}
            found.setdefault((key_print(salt, key), _host_of(provider, row.base_url)), set()).update(spoken)
    return found


def _is_known(one: _One, known: Known) -> bool:
    return one.speaks <= known.get((one.rows[0].print, _host_of(one.provider, one.base_url)), set())
