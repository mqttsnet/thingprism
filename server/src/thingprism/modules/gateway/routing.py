"""Which account answers a request next.

The user's order for a model comes first, then the pool decides with its own rules, the same ones that
windows use. An account that has failed in this request is not asked again.
"""

import difflib
import hashlib
import json
import uuid
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.errors import AppError
from thingprism.core.reasons import reason as any_reason
from thingprism.core.schemas import Reason
from thingprism.integrations.llm import Protocol, Target
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.proxies import ProxyEndpoint
from thingprism.modules.accounts import service as accounts
from thingprism.modules.pools import service as pools
from thingprism.modules.proxies import service as proxies

from . import catalog
from .callers import Caller, Refused
from .catalog import Offer
from .reasons import reason
from .running import REQUESTS


@dataclass(frozen=True, slots=True)
class Route:
    """One account to ask."""

    account_id: uuid.UUID
    provider: str
    account_name: str
    scope: str
    """The model, for rests that are about this model only."""
    target: Target
    proxy: ProxyEndpoint | None = field(default=None, repr=False)
    listed: bool = True
    """``False``: nobody knows whether this account has the model."""
    at_once: int | None = None
    """How many requests its pool gives it at the same time."""


@dataclass(frozen=True, slots=True)
class Wanted:
    """What an application asked for, once the names are settled."""

    asked: str
    model: str
    """Behind the alias."""
    conversation: str
    talks: bool = True
    """``False``: for speech, a picture or embeddings, which other models are for."""
    speaks: Protocol | None = None
    """Only accounts that speak this protocol themselves can answer."""


def settle(session: Session, caller: Caller, body: Mapping[str, Any], session_hint: str) -> Wanted:
    """Raises ``Refused`` when the application may not use this model."""
    asked = body.get("model")
    if not isinstance(asked, str) or not asked:
        raise Refused(reason("gateway_model_unknown", model="?"), 400)
    choices = catalog.choices(session, caller.workspace_id)
    model = choices.resolve(asked)
    if caller.models is not None and not {asked, model} & set(caller.models):
        raise Refused(reason("gateway_model_not_allowed", model=asked[:100]), 403)
    if choices.is_off(asked) or choices.is_off(model):
        raise Refused(reason("gateway_model_off", model=asked[:100]), 404)
    return Wanted(asked, model, conversation_of(caller, body, session_hint))


def conversation_of(caller: Caller, body: Mapping[str, Any], hint: str) -> str:
    """Something that stays the same through a conversation, so that it keeps its account and with it
    the vendor's cache. Tools send an id; otherwise the beginning of the conversation has to do. Only a
    digest leaves this function."""
    metadata = body.get("metadata")
    known = hint or body.get("prompt_cache_key") or body.get("conversation")
    if not known and isinstance(metadata, Mapping):
        known = metadata.get("user_id") or metadata.get("session_id")
    if not known:
        given = body.get("messages") or body.get("input") or body.get("contents")
        first = (
            next((m for m in given if isinstance(m, dict) and m.get("role") == "user"), None)
            if (isinstance(given, list))
            else given
        )
        rules = body.get("system") or body.get("instructions") or body.get("systemInstruction")
        known = [rules, first]
    text = json.dumps(known, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(f"{caller.app_id}\0{text}".encode()).hexdigest()


def next_route(
    session: Session,
    box: SecretBox,
    caller: Caller,
    wanted: Wanted,
    tried: Collection[uuid.UUID],
    now: datetime,
) -> Route:
    """Raises ``Refused`` when nobody is left, with the reason that says most."""
    everyone = catalog.offers(session, caller.workspace_id)
    at_once: dict[uuid.UUID, int | None] = {}
    if caller.pool_id is not None:  # that others have this model is not said, and not hinted at
        members = pools.member_rows(session, [caller.pool_id]).get(caller.pool_id, [])
        at_once = {m.account_id: m.max_concurrency for m in members}
        everyone = [o for o in everyone if o.account_id in at_once]
        if not everyone:
            raise Refused(any_reason("pool_empty"), 503)
    offers = [o for o in everyone if o.model(wanted.model, talks=wanted.talks) is not None]
    if not offers and wanted.talks and (drawn := [o for o in everyone if o.draws(wanted.model)]):
        # By its name it makes pictures or films, so nobody is offered it for a conversation. Whoever asks for
        # it all the same may know better: some services draw in the middle of one.
        wanted, offers = replace(wanted, talks=False), drawn
    if not everyone:
        raise Refused(reason("gateway_no_accounts"), 503)
    if not offers:
        raise Refused(_unknown(session, caller, wanted, everyone), 404)
    if wanted.speaks is not None:
        offers = [o for o in offers if wanted.speaks in o.speaks]
        if not offers:
            raise Refused(reason("gateway_cannot_count", model=wanted.asked[:100]), 501)
    order = catalog.choices(session, caller.workspace_id).order(wanted.model)
    skipped = set(tried)
    refusals: list[Refused] = []
    for group in _groups(offers, order, wanted.model):
        why, wait = reason("gateway_all_tried"), None
        while left := [offer for offer in group if offer.account_id not in skipped]:
            found, problem, wait = _first(session, caller, wanted, left, order, now)
            why = problem or why
            if found is None:
                break
            try:
                route = _route(session, box, caller, wanted, found)
                return replace(route, at_once=at_once.get(found.account_id))
            except AppError as exc:  # its key or its proxy cannot be used: that is no reason to give up
                why = Reason(code=exc.code, text=exc.message, params=exc.params)
                skipped.add(found.account_id)
        refusals.append(Refused(why, 429 if wait else 503, wait))
    raise refusals[0]  # about those that surely have the model


def _unknown(session: Session, caller: Caller, wanted: Wanted, everyone: list[Offer]) -> Reason:
    """Among hundreds of names a dot in place of a hyphen is hard to see. Only names it may use are told."""
    choices = catalog.choices(session, caller.workspace_id)
    there = {name for offer in everyone for name in (*offer.models, *offer.others)}
    aliases = {name: row.alias_of for name, row in choices.rows.items() if row.alias_of in there}
    names = [
        name
        for name in sorted(there | aliases.keys())
        if not name.endswith("*")
        and not choices.is_off(name)
        and not choices.is_off(aliases.get(name) or name)
        and (caller.models is None or name in caller.models)
    ]
    if near := difflib.get_close_matches(wanted.asked[:100], names, 1, 0.8):
        return reason("gateway_model_near", model=wanted.asked[:100], near=near[0])
    return reason("gateway_model_unknown", model=wanted.asked[:100])


def _groups(offers: list[Offer], order: list[uuid.UUID], model: str) -> list[list[Offer]]:
    """Who is asked first, and who when none of them can answer.

    Some accounts have no list of models: it has not been read yet, or the service has none. Such an
    account may know the model or not. When nobody else has it, all of them are asked. Otherwise only
    those that are likely to: of a vendor that has it, or a service whose address the user has typed in.
    The conversation is not sent to an unrelated vendor who can only refuse it.
    """
    sure = [o for o in offers if o.listed or model in o.typed or o.account_id in order]
    if not sure:
        return [offers]
    vendors = {o.provider for o in sure}
    perhaps = [o for o in offers if o not in sure and (o.provider in vendors or o.has_own_address)]
    return [sure, perhaps] if perhaps else [sure]


Found = tuple[Offer | None, Reason | None, int | None]
"""An account that can be used now; or why there is none, and the seconds until one can."""


def _first(
    session: Session,
    caller: Caller,
    wanted: Wanted,
    left: list[Offer],
    order: list[uuid.UUID],
    now: datetime,
) -> Found:
    """The accounts the user put in an order, one after the other, then the pool's choice of all."""
    for offer in catalog.in_order(left, order):
        if offer.account_id in order:
            found = _choose(session, caller, wanted, [offer], now)
            if found[0] is not None:
                return found
    return _choose(session, caller, wanted, left, now)


def _choose(session: Session, caller: Caller, wanted: Wanted, offers: list[Offer], now: datetime) -> Found:
    by_id = {offer.account_id: offer for offer in offers}
    if caller.pool_id is not None:
        busy = REQUESTS.busy_accounts(caller.workspace_id)
        choice = pools.pick(
            session,
            caller.workspace_id,
            caller.pool_id,
            now,
            model=wanted.model,
            conversation=wanted.conversation,
            only=set(by_id),
            busy=busy,
        )
        if choice.account_id is not None:
            return by_id[choice.account_id], None, None
        back = choice.earliest_return_at
        wait = _seconds(back, now)
        if wait is None and any(busy.get(aid, 0) > 0 for aid in by_id):
            wait = 2
        return None, choice.reason, wait
    rows = [row for row in accounts.api_accounts(session, caller.workspace_id) if row.id in by_id]
    states = accounts.states(session, rows, now, scope=wanted.model)
    why: Reason | None = None
    waits: list[int] = []
    for offer in offers:
        state = states.get(offer.account_id)
        if state is None:
            continue
        problem = state.why_not(now)
        if problem is None:
            return offer, None, None
        why = why or problem
        if (seconds := _seconds(state.resting_until, now)) is not None:
            waits.append(seconds)
    return None, why, min(waits, default=None)


def _seconds(until: datetime | None, now: datetime) -> int | None:
    return max(1, round((until - now).total_seconds())) if until is not None and until > now else None


def _route(session: Session, box: SecretBox, caller: Caller, wanted: Wanted, offer: Offer) -> Route:
    row = accounts.get(session, caller.workspace_id, offer.account_id)
    provider = registry.get(row.provider)
    if provider is None or provider.gateway is None:
        raise AppError.because(any_reason("provider_missing"))
    proxy = proxies.endpoint(session, box, row.proxy_id) if row.proxy_id is not None else None
    target = Target(
        vendor=provider.gateway.configured(row.options or {}),
        model=offer.model(wanted.model, talks=wanted.talks) or wanted.model,
        key=accounts.secret(session, box, row.id),
        base_url=row.base_url,
    )
    return Route(row.id, row.provider, row.name, wanted.model, target, proxy, listed=offer.listed)


def target_of(session: Session, box: SecretBox, workspace_id: uuid.UUID, account_id: uuid.UUID) -> Route:
    """An account by itself, to ask for its models."""
    offer = Offer(account_id, "", "", listed=False)
    nobody = Caller(uuid.UUID(int=0), workspace_id, "", "", None, None, False, None)
    return _route(session, box, nobody, Wanted("", "", ""), offer)


def route_for_account(
    session: Session, box: SecretBox, workspace_id: uuid.UUID, account_id: uuid.UUID, model: str
) -> Route:
    """Build a direct route for a specific API key account and model, for whoever tries it."""
    offers = catalog.offers(session, workspace_id)
    offer = next((o for o in offers if o.account_id == account_id), None)
    if offer is None:
        offer = Offer(account_id, "", "", listed=False)
    nobody = Caller(uuid.UUID(int=0), workspace_id, "", "", None, None, False, None)
    return _route(session, box, nobody, Wanted(model, model, ""), offer)
