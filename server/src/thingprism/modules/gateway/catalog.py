"""Which models there are and who answers them.

Every API key account has the list its vendor gave. The same model at several vendors is one model
here, known by its name without the vendor's prefix. The user can switch models off, say in which order
the accounts are tried, and give a model another name (an alias), so that applications keep working
when it is exchanged. Models nobody touched have no row of their own.
"""

import logging
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from thingprism.core.db import get_or_add, hold_row, utcnow
from thingprism.core.errors import Conflict, NotFound
from thingprism.integrations.llm import KINDS, Kind, Model, Protocol, Upstream, UpstreamFailure
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.providers.vendors import maker_of
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.schemas import AccountModels
from thingprism.modules.audit import service as audit
from thingprism.modules.workspace.service import WorkspaceContext

from .models import GatewayCatalog, GatewayModel
from .reasons import reason
from .schemas import GatewayAliasIn, GatewayModelOut, GatewayModelStep, GatewayModelUpdate

log = logging.getLogger("thingprism.gateway")

FRESH = timedelta(days=1)
AGAIN = timedelta(minutes=30)
"""After a list could not be read."""


class ModelNotFound(NotFound):
    code = "gateway_model_not_found"


class AliasNotFound(NotFound):
    code = "gateway_alias_not_found"


@dataclass(frozen=True, slots=True)
class Offer:
    """An account that may answer."""

    account_id: uuid.UUID
    provider: str
    name: str
    models: Mapping[str, str] = field(default_factory=dict)
    """Name here -> the vendor's own name."""
    others: Mapping[str, str] = field(default_factory=dict)
    """The same for speech, pictures, embeddings and the like. Nobody chooses them for a conversation."""
    makes: Mapping[str, Kind] = field(default_factory=dict)
    """What those are for, by their name here; the ones no endpoint asks for are not in it."""
    typed: frozenset[str] = frozenset()
    """Those of all these names that somebody has typed."""
    listed: bool = True
    """``False``: the vendor gave no list, so it may know any model."""
    has_own_address: bool = False
    """A service at an address the user has typed in. What it knows is anybody's guess."""
    speaks: tuple[Protocol, ...] = ()

    def model(self, name: str, *, talks: bool = True) -> str | None:
        """What the vendor calls it, or ``None`` when it does not have it. ``talks``: for a conversation."""
        for known in (self.models,) if talks else (self.models, self.others):
            if name in known:
                return known[name]
            if name in known.values():
                return name
        return None if self.listed else name

    def draws(self, name: str) -> bool:
        """It has a model of this name for pictures, or for something no endpoint is for, such as films."""
        return name in self.others and self.makes.get(name) in (None, "image")


@dataclass(frozen=True, slots=True)
class Choices:
    """The user's changes, read once per request."""

    rows: Mapping[str, GatewayModel]

    def resolve(self, name: str) -> str:
        """An alias becomes the model behind it. ``claude-*`` answers for every name that begins so,
        the longest such alias first."""
        row = self.rows.get(name)
        if row is None:
            aliases = [n for n, r in self.rows.items() if r.alias_of and n.endswith("*")]
            stems = [n for n in aliases if name.startswith(n[:-1])]
            row = self.rows[max(stems, key=len)] if stems else None
        return row.alias_of if row is not None and row.alias_of and row.enabled else name

    def is_off(self, name: str) -> bool:
        row = self.rows.get(name)
        return row is not None and not row.enabled

    def order(self, name: str) -> list[uuid.UUID]:
        row = self.rows.get(name)
        return [uuid.UUID(id) for id in row.order or []] if row is not None else []

    def fallbacks(self, asked: str, resolved: str) -> list[str]:
        """Ordered fallback model targets configured on ``asked`` or its resolved target ``resolved``."""
        seen: set[str] = {asked, resolved}
        out: list[str] = []
        for candidate_key in (asked, resolved):
            row = self.rows.get(candidate_key)
            if row is None or not row.fallback_models:
                continue
            for item in row.fallback_models:
                target = self.resolve(item)
                if target not in seen and not self.is_off(item) and not self.is_off(target):
                    seen.add(target)
                    out.append(target)
        return out


def offers(session: Session, workspace_id: uuid.UUID) -> list[Offer]:
    """The accounts the gateway may use, in the order they were added."""
    rows = accounts.api_accounts(session, workspace_id)
    lists = {
        row.account_id: row
        for row in session.scalars(select(GatewayCatalog).where(GatewayCatalog.workspace_id == workspace_id))
    }
    out = []
    for row in rows:
        known = lists.get(row.id)
        entries = known.models if known is not None else []
        models = {e["name"]: e["id"] for e in entries if "for" not in e}
        others = [e for e in entries if "for" in e]
        own = row.base_url is not None
        vendor = provider.gateway if (provider := registry.get(row.provider)) is not None else None
        vendor = vendor.configured(row.options or {}) if vendor is not None else None
        out.append(
            Offer(
                row.id,
                row.provider,
                row.name,
                models,
                {e["name"]: e["id"] for e in others},
                {e["name"]: kind for e in others if (kind := _kind(e, vendor)) is not None},
                frozenset(e["name"] for e in entries if "typed" in e),
                listed=any("typed" not in e for e in entries),
                has_own_address=own,
                speaks=tuple(vendor.addresses) if vendor is not None else (),
            )
        )
    return out


def _kind(entry: Mapping[str, str], vendor: Upstream | None) -> Kind | None:
    """Lists that were read before 0.2.0 do not say it, and stay for a day."""
    for kind in KINDS:
        if kind == entry["for"]:
            return kind
    return vendor.makes(entry["id"]) if vendor is not None else None


def about(
    session: Session, workspace_id: uuid.UUID, account_id: uuid.UUID
) -> tuple[Mapping[Protocol, Upstream], list[str]]:
    """What can be chosen for an account when it is tried: the formats, and its models by the vendor's own
    names."""
    row = accounts.get(session, workspace_id, account_id)
    provider = registry.get(row.provider)
    vendor = provider.gateway if provider is not None else None
    formats = vendor.formats(row.options or {}) if vendor is not None else {}
    known = session.get(GatewayCatalog, account_id)
    return formats, [e["id"] for e in known.models if "for" not in e] if known is not None else []


def choices(session: Session, workspace_id: uuid.UUID) -> Choices:
    rows = session.scalars(select(GatewayModel).where(GatewayModel.workspace_id == workspace_id))
    return Choices({row.name: row for row in rows})


def in_order(found: Sequence[Offer], order: Sequence[uuid.UUID]) -> list[Offer]:
    """The user's order first, then the rest as they come."""
    place = {account_id: number for number, account_id in enumerate(order)}
    return sorted(found, key=lambda offer: place.get(offer.account_id, len(place)))


def list_models(session: Session, workspace_id: uuid.UUID) -> list[GatewayModelOut]:
    """Those for conversations, aliases first, and then what makes something else (``makes``)."""
    known, changed = offers(session, workspace_id), choices(session, workspace_id)
    names = {name for offer in known for name in offer.models}
    aliases = {name: row for name, row in changed.rows.items() if row.alias_of}
    makes: dict[str, Kind] = {
        name: kind for offer in known for name, kind in offer.makes.items() if name not in names
    }
    out = []
    everything = names | aliases.keys() | makes.keys()
    for name in sorted(everything, key=lambda n: (_other(n, makes, aliases), n not in aliases, n.lower())):
        row = changed.rows.get(name)
        target = aliases[name].alias_of or name if name in aliases else name
        other = _other(name, makes, aliases)
        steps = in_order(
            [offer for offer in known if target in (offer.makes if other else offer.models)],
            changed.order(target),
        )
        out.append(
            GatewayModelOut(
                name=name,
                alias_of=aliases[name].alias_of if name in aliases else None,
                enabled=row.enabled if row is not None else True,
                order=[
                    GatewayModelStep(
                        provider=o.provider,
                        account_id=o.account_id,
                        account_name=o.name,
                        typed=target in o.typed,
                        model=o.model(target, talks=False),
                    )
                    for o in steps
                ],
                fallbacks=list(row.fallback_models or []) if row is not None else [],
                makes=makes[name] if other else None,
                maker=maker.id if (maker := maker_of(target)) is not None else None,
            )
        )
    return out


def _other(name: str, makes: Mapping[str, Kind], aliases: Mapping[str, GatewayModel]) -> bool:
    return name in makes and name not in aliases


def for_talking(session: Session, workspace_id: uuid.UUID) -> list[GatewayModelOut]:
    return [model for model in list_models(session, workspace_id) if model.makes is None]


def names_for(
    session: Session,
    workspace_id: uuid.UUID,
    allowed: Sequence[str] | None,
    members: set[uuid.UUID] | None,
) -> list[tuple[str, Kind | None]]:
    """What an application may ask for, and what it is for when it is no conversation: ``allowed`` are its
    own models, ``members`` its accounts."""
    out = []
    for model in list_models(session, workspace_id):
        steps = [s for s in model.order if members is None or s.account_id in members]
        may = allowed is None or model.name in allowed or model.alias_of in allowed
        if may and model.enabled and steps and not model.name.endswith("*"):
            out.append((model.name, model.makes))
    return out


# ------------------------------------------------------------------ changing them


def update(session: Session, ctx: WorkspaceContext, name: str, data: GatewayModelUpdate) -> GatewayModelOut:
    shown = _shown(session, ctx, name)
    row = choices(session, ctx.workspace_id).rows.get(name)
    if row is None:
        row = GatewayModel(workspace_id=ctx.workspace_id, name=name, enabled=True)
        session.add(row)
    if data.enabled is not None:
        row.enabled = data.enabled
    if data.order is not None:
        if row.alias_of:
            raise Conflict("别名没有自己的顺序，请在它对应的模型上调整", code="gateway_alias_order")
        known = {offer.account_id for offer in offers(session, ctx.workspace_id)}
        if not set(data.order) <= known:
            raise NotFound("账号不存在", code="account_not_found")
        row.order = [str(id) for id in dict.fromkeys(data.order)] or None
    if data.fallbacks is not None:
        known_models = {m.name for m in for_talking(session, ctx.workspace_id) if not m.name.endswith("*")}
        cleaned: list[str] = []
        for item in dict.fromkeys(s.strip() for s in data.fallbacks if s.strip()):
            if item == name or (row.alias_of and item == row.alias_of):
                raise Conflict.because(reason("gateway_fallback_self"))
            if item not in known_models:
                raise ModelNotFound("没有这个模型")
            cleaned.append(item)
        row.fallback_models = cleaned or None
    session.flush()
    _audit(session, ctx, shown.name)
    return _shown(session, ctx, name)


def _shown(session: Session, ctx: WorkspaceContext, name: str) -> GatewayModelOut:
    found = next((m for m in list_models(session, ctx.workspace_id) if m.name == name), None)
    if found is None:
        raise ModelNotFound("没有这个模型")
    return found


def add_alias(session: Session, ctx: WorkspaceContext, data: GatewayAliasIn) -> GatewayModelOut:
    """The alias may have the name of a model nobody offers, but not of one that is there."""
    known = {m.name: m for m in list_models(session, ctx.workspace_id)}
    if data.name in known:
        raise Conflict.because(reason("gateway_same_name", name=data.name))
    target = known.get(data.alias_of)
    if target is None or target.alias_of is not None or target.makes is not None:
        raise ModelNotFound("没有这个模型")
    row = choices(session, ctx.workspace_id).rows.get(data.name)
    if row is None:
        row = GatewayModel(workspace_id=ctx.workspace_id, name=data.name)
        session.add(row)
    row.alias_of, row.enabled, row.order = data.alias_of, True, None
    session.flush()
    _audit(session, ctx, data.name)
    return _shown(session, ctx, data.name)


def remove_alias(session: Session, ctx: WorkspaceContext, name: str) -> None:
    row = choices(session, ctx.workspace_id).rows.get(name)
    if row is None or row.alias_of is None:
        raise AliasNotFound("没有这个别名")
    session.delete(row)
    session.flush()
    _audit(session, ctx, name)


def _audit(session: Session, ctx: WorkspaceContext, name: str) -> None:
    audit.record(session, ctx, "gateway.models_changed", target_type="gateway_model", target_label=name)


# ------------------------------------------------------------------ the vendors' lists


def all_api_account_ids(session: Session, workspace_id: uuid.UUID) -> list[uuid.UUID]:
    """Every API key account in the workspace, for an on-demand catalog refresh."""
    return [row.id for row in accounts.api_accounts(session, workspace_id)]


def outdated(
    session: Session, now: datetime, workspace_id: uuid.UUID, *, since: datetime | None = None
) -> list[uuid.UUID]:
    """API key accounts whose list is missing or old. ``since``: when this server was started. It may have
    been updated before and sort models in another way now, so a list from earlier is read once more."""
    out = []
    for row in accounts.api_accounts(session, workspace_id):
        known = session.get(GatewayCatalog, row.id)
        wait = AGAIN if known is not None and known.error_code else FRESH
        read = known.fetched_at if known is not None else None
        if read is None or read < now - wait or (since is not None and read < since - AGAIN):
            out.append(row.id)
    return out


def store_list(
    session: Session, workspace_id: uuid.UUID, account_id: uuid.UUID, found: list[Model] | UpstreamFailure
) -> None:
    """A list that could not be read leaves the last one in place."""
    row = _held(session, workspace_id, account_id)
    row.fetched_at = utcnow()
    if isinstance(found, UpstreamFailure):
        row.error_code = found.reason_code
        log.info("the models of an account could not be listed: %s", found.kind)
        return
    row.error_code = None
    # Two of the vendor's names may come down to one; the first is kept.
    names: dict[str, dict[str, str]] = {}
    for model in found:
        entry = {"id": model.id, "name": model.name}
        names.setdefault(model.name, entry if model.talks else {**entry, "for": model.makes or "other"})
    for entry in row.models:
        if "typed" in entry and names:  # what somebody has typed stays, unless the list has it now
            names.setdefault(entry["name"], entry)
    if names or not any("typed" in entry for entry in row.models):
        row.models = list(names.values())


def _held(session: Session, workspace_id: uuid.UUID, account_id: uuid.UUID) -> GatewayCatalog:
    """The list and what somebody types into it may come at the same moment, and both go into one row."""
    get_or_add(session, GatewayCatalog, account_id, workspace_id=workspace_id, models=[])
    row = hold_row(session, GatewayCatalog, account_id)
    if row is None:
        raise NotFound("账号不存在", code="account_not_found")
    return row


def known(session: Session, account_id: uuid.UUID) -> AccountModels:
    row = session.get(GatewayCatalog, account_id)
    entries = row.models if row is not None else []
    return AccountModels(
        listed=any("typed" not in entry for entry in entries),
        typed=[entry["id"] for entry in entries if "typed" in entry],
    )


def typed(session: Session, account: accounts.Account, before: Sequence[str]) -> list[str]:
    """In the order they had ``before``, new ones behind."""
    row, provider = session.get(GatewayCatalog, account.id), registry.get(account.provider)
    if row is None or provider is None or provider.gateway is None:
        return []
    own = [entry["id"] for entry in row.models if "typed" in entry]
    listed = {entry["name"] for entry in row.models if "typed" not in entry}
    stay = [name for name in before if name in own or provider.gateway.name_of(name) in listed]
    return [*stay, *(name for name in own if name not in stay)]


def type_in(session: Session, account: accounts.Account, names: Sequence[str]) -> None:
    """The names somebody types for an account, in place of those typed before."""
    provider = registry.get(account.provider)
    if provider is None or provider.gateway is None:
        return
    vendor, row = provider.gateway, _held(session, account.workspace_id, account.id)
    vendor = vendor.configured(account.options or {})
    found = {entry["name"]: entry for entry in row.models if "typed" not in entry}
    for name in names:
        entry = {"id": name, "name": vendor.name_of(name), "typed": "yes"}
        if (kind := vendor.makes(name)) is not None:
            entry["for"] = kind
        found.setdefault(entry["name"], entry)
    row.models = list(found.values())
    session.flush()
