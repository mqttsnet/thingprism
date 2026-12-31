"""Answering an application: ask an account, and the next one when it fails.

A request goes to another account only while the application has received nothing; what has begun
stays where it is, or its beginning would be said twice (``integrations.llm.exchange`` sees to that).
The database is only touched between the steps, on other threads, and never held while a model speaks.
"""

import asyncio
import contextlib
import logging
import time
import uuid
from collections import OrderedDict
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

import anyio.to_thread
import httpx2
from sqlalchemy.orm import Session, sessionmaker

from thingprism.core.crypto import SecretBox
from thingprism.core.db import transaction_again, utcnow
from thingprism.core.errors import AppError
from thingprism.core.ratelimit import RateLimit
from thingprism.core.schemas import Reason
from thingprism.integrations.llm import (
    MediaAnswer,
    Protocol,
    RequestError,
    UpstreamFailure,
    send,
    send_endpoint,
)
from thingprism.integrations.llm.conversation import Request
from thingprism.integrations.llm.exchange import CODECS, Answer
from thingprism.integrations.proxies import ProxyEndpoint
from thingprism.integrations.web import AddressRule, no_cookies
from thingprism.modules.accounts import service as accounts

from . import apps, catalog, records, routing
from .callers import Caller, Refused
from .reasons import reason
from .records import Step, Story
from .routing import Route
from .running import REQUESTS, Running
from .schemas import GatewayModelTestOut
from .telling import TELLING

log = logging.getLogger("thingprism.gateway")

MOST_ACCOUNTS = 6
"""How many accounts one request may try."""
AGAIN = 2
"""How often to ask the same account again when it only has too much to do at once."""
AGAIN_AFTER = 1.0
PER_MINUTE = 600
WRONG_KEYS = 20
CLIENTS = 32
AT_ONCE = 50
"""Requests of one application at the same time. More is a mistake, or meant to keep the others out."""
AT_ONCE_PERSON = 100
"""The same for all applications one person has connected: nobody limits how many those are."""
CONNECTIONS = 400
"""To all vendors together that are reached in the same way."""
COUNT_ON_SECONDS = 5.0
"""How long an answer is read on after its client has left. The vendor counts the tokens at the very end."""

STATUS = {
    "rate_limited": 429,
    "quota_exhausted": 429,
    "too_many_parallel": 429,
    "too_long": 400,
    "model_not_found": 404,
    "bad_request": 400,
    "content_refused": 400,
    "no_room": 503,
}
"""What the application sees. A refused upstream key is our problem and not the application's: 502."""


@dataclass(slots=True)
class Reply:
    """What goes back over HTTP."""

    status: int
    body: dict[str, Any] | None = None
    chunks: AsyncIterator[bytes] | None = None
    retry_after: int | None = None
    raw: bytes | None = None
    media_type: str | None = None
    headers: dict[str, str] = field(default_factory=dict)


class Gateway:
    """One per process, kept in ``app.state.gateway``."""

    def __init__(
        self,
        factory: sessionmaker[Session],
        box: SecretBox,
        *,
        addresses: AddressRule | None = None,
        transport: httpx2.AsyncBaseTransport | None = None,
    ) -> None:
        self._addresses = addresses or AddressRule()
        self.transport = transport
        """Tests put a scripted service here."""
        self._factory = factory
        self._box = box
        self._clients: OrderedDict[str, httpx2.AsyncClient] = OrderedDict()
        self._loop: asyncio.AbstractEventLoop | None = None
        self.requests = RateLimit(PER_MINUTE, 60)
        self.wrong_keys = RateLimit(WRONG_KEYS, 60)

    # -------------------------------------------------------------- who asks

    async def caller(self, key: str, client_ip: str | None) -> Caller:
        """The application behind a key. Raises ``Refused``.

        Many wrong keys from one address are told to slow down. The right one always gets through: others
        may share the address, such as a web page open on this computer, or everybody behind a proxy of the
        server's own. Guessing is hopeless anyway, the keys are long enough. No key at all is no guess."""
        if not key:
            raise Refused(reason("gateway_key_wrong"), 401)
        place = client_ip or "?"

        def look() -> Caller:
            with self._factory() as session:
                return apps.authenticate(session, key, client_ip)

        try:
            caller = await anyio.to_thread.run_sync(look)
        except Refused as exc:
            if exc.status != 401:
                raise
            if wait := self.wrong_keys.wait(place):
                raise Refused(reason("gateway_too_often"), 429, wait) from None
            self.wrong_keys.hit(place)
            raise
        effective_rpm = min(PER_MINUTE, caller.rpm_limit) if caller.rpm_limit is not None else PER_MINUTE
        if wait := self.requests.wait(str(caller.app_id), limit=effective_rpm):
            why = (
                reason("gateway_rpm_limit_reached", limit=caller.rpm_limit)
                if caller.rpm_limit is not None
                else reason("gateway_too_often")
            )
            raise Refused(why, 429, wait)
        self.requests.hit(str(caller.app_id))
        return caller

    # -------------------------------------------------------------- the answer

    async def answer(
        self, caller: Caller, protocol: Protocol, body: dict[str, Any], headers: Mapping[str, str]
    ) -> Reply:
        """Never raises for anything an application or a vendor did."""
        story = Story(caller, protocol, streamed=body.get("stream") is True)
        running = REQUESTS.begin(caller, story.id)
        story.shown = TELLING.begins(caller)
        try:
            reply = await self._answer(story, running, body, headers)
        except BaseException:
            REQUESTS.over(running)
            _tell_ended(story)
            raise
        if reply.chunks is None:  # a stream goes on, and ends it itself
            REQUESTS.over(running)
        return reply

    async def answer_endpoint(
        self,
        caller: Caller,
        path: str,
        model: str,
        *,
        json_body: dict[str, Any] | None = None,
        raw_body: bytes | None = None,
        content_type: str | None = None,
        headers: Mapping[str, str],
    ) -> Reply:
        """OpenAI-compatible non-chat endpoint (embeddings, images, audio) with full routing and failover."""
        story = Story(caller, "chat", streamed=False)
        running = REQUESTS.begin(caller, story.id)
        story.shown = TELLING.begins(caller)
        try:
            reply = await self._answer_endpoint(
                story,
                running,
                path,
                model,
                json_body=json_body,
                raw_body=raw_body,
                content_type=content_type,
                headers=headers,
            )
        except BaseException:
            REQUESTS.over(running)
            _tell_ended(story)
            raise
        REQUESTS.over(running)
        return reply

    async def _answer_endpoint(
        self,
        story: Story,
        running: Running,
        path: str,
        model: str,
        *,
        json_body: dict[str, Any] | None,
        raw_body: bytes | None,
        content_type: str | None,
        headers: Mapping[str, str],
    ) -> Reply:
        if REQUESTS.of_app(story.caller.app_id) > AT_ONCE:
            return await self._refuse(story, reason("gateway_too_many_at_once", limit=AT_ONCE), 429, 2)
        person = story.caller.user_id
        if person is not None and REQUESTS.of_person(person) > AT_ONCE_PERSON:
            why = reason("gateway_person_too_many_at_once", limit=AT_ONCE_PERSON)
            return await self._refuse(story, why, 429, 2)
        try:
            answer = await running.unless_cut(
                self._ask_endpoint(
                    story,
                    running,
                    path,
                    model,
                    json_body=json_body,
                    raw_body=raw_body,
                    content_type=content_type,
                    headers=headers,
                )
            )
        except Refused as exc:
            if story.steps and story.steps[-1].left_because is None:
                story.steps[-1].left_because = exc.reason.code
            return await self._refuse(story, exc.reason, exc.status, exc.retry_after)
        except UpstreamFailure as exc:
            status = STATUS.get(exc.kind, 502)
            wait = round(exc.retry_after) if exc.retry_after is not None else None
            detail = exc.detail if not exc.switches else ""
            return await self._refuse(story, reason(exc.reason_code), status, wait, detail)
        except asyncio.CancelledError:
            story.status, story.note = 499, reason("gateway_client_left")
            with anyio.CancelScope(shield=True):
                await self._write(story)
            raise
        story.outcome = answer.outcome
        if story.shown:
            TELLING.speaks(story.caller, story.id, story.steps[-1].account_id)
        await self._write(story)
        return Reply(200, raw=answer.content, media_type=answer.media_type, headers=_reply_headers(story))

    async def _ask_endpoint(
        self,
        story: Story,
        running: Running,
        path: str,
        model: str,
        *,
        json_body: dict[str, Any] | None,
        raw_body: bytes | None,
        content_type: str | None,
        headers: Mapping[str, str],
    ) -> MediaAnswer:
        story.asked = "".join(c for c in model[:200] if c.isprintable())
        probe = {"model": model}

        def settle(session: Session) -> tuple[routing.Wanted, list[str]]:
            apps.check_still_welcome(session, story.caller, utcnow())
            wanted = routing.settle(session, story.caller, "chat", probe, "")
            return wanted, _fallback_chain(session, story.caller, wanted)

        wanted, fallbacks = await self._with_session(settle)
        story.model, story.conversation = wanted.model, wanted.conversation
        candidates = [wanted.model, *[m for m in fallbacks if m != wanted.model]]
        last: UpstreamFailure | None = None
        last_refused: Refused | None = None
        remaining = MOST_ACCOUNTS
        for current_model in candidates:
            model_wanted = routing.Wanted(wanted.asked, current_model, wanted.conversation)
            tried_here: set[uuid.UUID] = set()
            while remaining > 0:
                try:
                    route = await self._with_session(
                        lambda session, tried=set(tried_here), mw=model_wanted: routing.next_route(
                            session, self._box, story.caller, mw, tried, utcnow()
                        )
                    )
                except Refused as exc:
                    if exc.status in (401, 403):
                        raise
                    last_refused = last_refused or exc
                    break
                remaining -= 1
                tried_here.add(route.account_id)
                step = Step(route.provider, route.account_id, route.account_name, model=current_model)
                story.steps.append(step)
                REQUESTS.set_account(running, route.account_id)
                _tell_asked(story)
                effective_json = {**json_body, "model": route.target.model} if json_body is not None else None
                try:
                    return await self._one_endpoint(
                        route,
                        path,
                        json_body=effective_json,
                        raw_body=raw_body,
                        content_type=content_type,
                        headers=headers,
                    )
                except UpstreamFailure as exc:
                    step.left_because = exc.reason_code
                    if not exc.switches and (route.listed or exc.kind != "model_not_found"):
                        raise
                    if last is None or exc.switches:
                        last = exc
        if last is not None:
            raise last
        if last_refused is not None:
            raise last_refused
        raise Refused(reason("gateway_all_tried"), 503)

    async def _one_endpoint(
        self,
        route: Route,
        path: str,
        *,
        json_body: dict[str, Any] | None,
        raw_body: bytes | None,
        content_type: str | None,
        headers: Mapping[str, str],
    ) -> MediaAnswer:
        client = self._client(route.proxy)
        for attempt in range(AGAIN + 1):
            try:
                answer = await send_endpoint(
                    client,
                    route.target,
                    path,
                    json_body=json_body,
                    raw_body=raw_body,
                    content_type=content_type,
                    headers=headers,
                )
            except UpstreamFailure as exc:
                if exc.kind == "too_many_parallel" and attempt < AGAIN:
                    await asyncio.sleep(min(exc.retry_after or AGAIN_AFTER, 5.0))
                    continue
                if exc.switches and exc.kind not in ("proxy_down", "address_refused", "no_room"):
                    await self._with_session(lambda session, exc=exc: _failed(session, route, exc))
                raise
            await self._with_session(
                lambda session: accounts.succeeded(session, route.account_id, route.scope)
            )
            return answer
        raise AssertionError("unreachable")

    async def _answer(
        self, story: Story, running: Running, body: dict[str, Any], headers: Mapping[str, str]
    ) -> Reply:
        protocol = story.protocol
        if REQUESTS.of_app(story.caller.app_id) > AT_ONCE:
            return await self._refuse(story, reason("gateway_too_many_at_once", limit=AT_ONCE), 429, 2)
        person = story.caller.user_id
        if person is not None and REQUESTS.of_person(person) > AT_ONCE_PERSON:
            why = reason("gateway_person_too_many_at_once", limit=AT_ONCE_PERSON)
            return await self._refuse(story, why, 429, 2)
        try:
            answer = await running.unless_cut(self._ask(story, running, body, headers))
        except Refused as exc:
            if story.steps and story.steps[-1].left_because is None:  # stopped while it was asked
                story.steps[-1].left_because = exc.reason.code
            return await self._refuse(story, exc.reason, exc.status, exc.retry_after)
        except RequestError as exc:
            story.status, story.note = 400, reason("upstream_bad_request")
            await self._write(story)
            return Reply(400, CODECS[protocol].write_error(400, exc.message, "invalid_request"))
        except RecursionError:
            story.status, story.note = 400, reason("upstream_bad_request")
            await self._write(story)
            message = "The request is nested too deeply."
            return Reply(400, CODECS[protocol].write_error(400, message, "invalid_request"))
        except UpstreamFailure as exc:
            status = STATUS.get(exc.kind, 502)
            wait = round(exc.retry_after) if exc.retry_after is not None else None
            detail = exc.detail if not exc.switches else ""
            return await self._refuse(story, reason(exc.reason_code), status, wait, detail)
        except asyncio.CancelledError:
            story.status, story.note = 499, reason("gateway_client_left")
            with anyio.CancelScope(shield=True):
                await self._write(story)
            raise
        story.outcome = answer.outcome
        if story.shown:
            TELLING.speaks(story.caller, story.id, story.steps[-1].account_id)
        reply_headers = _reply_headers(story)
        if answer.chunks is None:
            await self._write(story)
            return Reply(200, answer.body, headers=reply_headers)
        return Reply(200, chunks=self._passed_on(story, answer, running), headers=reply_headers)

    async def probe(
        self, workspace_id: uuid.UUID, model: str, account_id: uuid.UUID | None = None
    ) -> GatewayModelTestOut:
        """Send a minimal live probe to verify connectivity, routing and latency for a gateway model."""
        started = time.monotonic()

        def pick(session: Session) -> tuple[str, Route]:
            resolved = catalog.choices(session, workspace_id).resolve(model)
            if account_id is not None:
                return resolved, routing.route_for_account(
                    session, self._box, workspace_id, account_id, resolved
                )
            admin_caller = Caller(uuid.UUID(int=0), workspace_id, "probe", "", None, None, False, None)
            wanted = routing.Wanted(model, resolved, "")
            return resolved, routing.next_route(
                session, self._box, admin_caller, wanted, frozenset(), utcnow()
            )

        try:
            resolved, route = await self._with_session(pick)
        except Refused as exc:
            return GatewayModelTestOut(
                ok=False,
                model=model,
                resolved_model=model,
                latency_ms=round((time.monotonic() - started) * 1000),
                status=exc.status,
                error=exc.reason,
            )
        except AppError as exc:
            return GatewayModelTestOut(
                ok=False,
                model=model,
                resolved_model=model,
                latency_ms=round((time.monotonic() - started) * 1000),
                status=exc.status,
                error=Reason(code=exc.code, text=exc.message, params=exc.params),
            )

        client = self._client(route.proxy)
        probe_body: dict[str, Any] = {
            "model": route.target.model,
            "messages": [{"role": "user", "content": "ping"}],
            "max_tokens": 1,
            "stream": False,
        }
        try:
            await asyncio.wait_for(send(client, route.target, "chat", probe_body, headers={}), timeout=20.0)
        except TimeoutError:
            return GatewayModelTestOut(
                ok=False,
                model=model,
                resolved_model=resolved,
                account_id=route.account_id,
                account_name=route.account_name,
                provider=route.provider,
                latency_ms=round((time.monotonic() - started) * 1000),
                status=504,
                error=reason("vendor_unreachable"),
                detail="timeout",
            )
        except UpstreamFailure as exc:
            return GatewayModelTestOut(
                ok=False,
                model=model,
                resolved_model=resolved,
                account_id=route.account_id,
                account_name=route.account_name,
                provider=route.provider,
                latency_ms=round((time.monotonic() - started) * 1000),
                status=STATUS.get(exc.kind, 502),
                error=reason(exc.reason_code),
                detail=exc.detail,
            )
        await self._with_session(lambda session: accounts.succeeded(session, route.account_id, route.scope))
        return GatewayModelTestOut(
            ok=True,
            model=model,
            resolved_model=resolved,
            account_id=route.account_id,
            account_name=route.account_name,
            provider=route.provider,
            latency_ms=round((time.monotonic() - started) * 1000),
            status=200,
        )

    async def _refuse(
        self, story: Story, why: Reason, status: int, retry_after: int | None, detail: str = ""
    ) -> Reply:
        story.status, story.note = status, why
        await self._write(story)
        message = f"{why.text}（{detail}）" if detail else why.text
        body = CODECS[story.protocol].write_error(status, message, why.code)
        return Reply(status, body, retry_after=retry_after)

    async def _ask(
        self, story: Story, running: Running, body: dict[str, Any], headers: Mapping[str, str]
    ) -> Answer:
        """The first answer. Raises ``Refused``, ``RequestError`` or the last ``UpstreamFailure``."""
        hint = headers.get("x-claude-code-session-id") or headers.get("session_id") or ""
        story.asked = "".join(c for c in str(body.get("model") or "")[:200] if c.isprintable())

        def settle(session: Session) -> tuple[routing.Wanted, list[str]]:
            apps.check_still_welcome(session, story.caller, utcnow())
            wanted = routing.settle(session, story.caller, story.protocol, body, hint)
            return wanted, _fallback_chain(session, story.caller, wanted)

        wanted, fallbacks = await self._with_session(settle)
        story.model, story.conversation = wanted.model, wanted.conversation
        candidates = [wanted.model, *[m for m in fallbacks if m != wanted.model]]
        last: UpstreamFailure | None = None
        last_refused: Refused | None = None
        remaining = MOST_ACCOUNTS
        for current_model in candidates:
            model_wanted = routing.Wanted(wanted.asked, current_model, wanted.conversation)
            tried_here: set[uuid.UUID] = set()
            while remaining > 0:
                try:
                    route = await self._with_session(
                        lambda session, tried=set(tried_here), mw=model_wanted: routing.next_route(
                            session, self._box, story.caller, mw, tried, utcnow()
                        )
                    )
                except Refused as exc:
                    if exc.status in (401, 403):
                        raise
                    last_refused = last_refused or exc
                    break
                remaining -= 1
                tried_here.add(route.account_id)
                step = Step(route.provider, route.account_id, route.account_name, model=current_model)
                story.steps.append(step)
                REQUESTS.set_account(running, route.account_id)
                _tell_asked(story)
                try:
                    return await self._one(route, story.protocol, body, headers)
                except UpstreamFailure as exc:
                    step.left_because = exc.reason_code
                    if not exc.switches and (route.listed or exc.kind != "model_not_found"):
                        raise
                    if last is None or exc.switches:  # "no such model" says less than why the others failed
                        last = exc
        if last is not None:
            raise last
        if last_refused is not None:
            raise last_refused
        raise Refused(reason("gateway_all_tried"), 503)

    async def _one(
        self, route: Route, protocol: Protocol, body: dict[str, Any], headers: Mapping[str, str]
    ) -> Answer:
        """Ask one account, again after a moment when it is only busy."""
        client = self._client(route.proxy)
        for attempt in range(AGAIN + 1):
            try:
                answer = await send(client, route.target, protocol, body, headers=headers)
            except UpstreamFailure as exc:
                if exc.kind == "too_many_parallel" and attempt < AGAIN:
                    await asyncio.sleep(min(exc.retry_after or AGAIN_AFTER, 5.0))
                    continue
                if exc.switches and exc.kind not in (
                    "proxy_down",
                    "address_refused",
                    "no_room",
                ):  # not the account's fault
                    await self._with_session(lambda session, exc=exc: _failed(session, route, exc))
                raise
            await self._with_session(
                lambda session: accounts.succeeded(session, route.account_id, route.scope)
            )
            return answer
        raise AssertionError("unreachable")

    async def _passed_on(self, story: Story, answer: Answer, running: Running) -> AsyncIterator[bytes]:
        assert answer.chunks is not None  # noqa: S101 - only called for streams
        left = False
        try:
            while (chunk := await running.unless_cut(_next(answer.chunks))) is not None:
                yield chunk
        except Refused as exc:
            story.status, story.note = exc.status, exc.reason
            writer = CODECS[story.protocol].writer(Request(model=story.asked, messages=()))
            yield writer.fail(exc.reason.text, exc.reason.code)
        except (asyncio.CancelledError, GeneratorExit):
            story.status, story.note, left = 499, reason("gateway_client_left"), True
            raise
        finally:
            with anyio.CancelScope(shield=True):
                with contextlib.suppress(Exception):
                    if left:
                        await answer.read_on(COUNT_ON_SECONDS)
                    await answer.aclose()
                if (failure := answer.outcome.failure) is not None:
                    story.status, story.note = 502, reason(failure.reason_code)
                await self._write(story)
                REQUESTS.over(running)

    # -------------------------------------------------------------- database and connections

    async def _with_session[T](self, work: Callable[[Session], T]) -> T:
        return await anyio.to_thread.run_sync(lambda: transaction_again(self._factory, work))

    async def _write(self, story: Story) -> None:
        """Keeping records must not cost the application its answer."""
        _tell_ended(story)
        try:
            await self._with_session(lambda session: records.write(session, story))
        except Exception:
            log.exception("a gateway request could not be recorded")

    def _client(self, proxy: ProxyEndpoint | None) -> httpx2.AsyncClient:
        """A client per proxy, kept open, so that not every request begins with a handshake."""
        loop = asyncio.get_running_loop()
        if self._loop is not loop:  # another event loop cannot use the old connections
            self._clients.clear()
            self._loop = loop
        key = proxy.url if proxy is not None else ""
        client = self._clients.pop(key, None)
        if client is None or client.is_closed:
            client = self.new_client(proxy)
        self._clients[key] = client
        if len(self._clients) > CLIENTS:
            self._clients.popitem(last=False)  # closed when its last request is over
        return client

    def new_client(self, proxy: ProxyEndpoint | None) -> httpx2.AsyncClient:
        """Leads through the account's proxy, and nowhere without it: the environment's own proxy
        settings are ignored. An address the user has typed in keeps to the installation's rule.

        Several accounts share a client, so it remembers no cookies: one that a vendor sets for the first
        account would be sent with the second, and tell the vendor that they belong together."""
        if self.transport is not None:
            return httpx2.AsyncClient(transport=self.transport, trust_env=False, cookies=no_cookies())
        return self._addresses.async_client(
            cookies=no_cookies(),
            proxy=proxy.url if proxy is not None else None,
            limits=httpx2.Limits(max_connections=CONNECTIONS, max_keepalive_connections=20),
        )

    async def close(self) -> None:
        clients, self._clients = list(self._clients.values()), OrderedDict()
        for client in clients:
            with contextlib.suppress(Exception):
                await client.aclose()


def _fallback_chain(session: Session, caller: Caller, wanted: routing.Wanted) -> list[str]:
    """Enabled fallback models for ``wanted`` that ``caller`` is allowed to use."""
    raw = catalog.choices(session, caller.workspace_id).fallbacks(wanted.asked, wanted.model)
    if caller.models is None:
        return raw
    allowed = set(caller.models)
    return [m for m in raw if m in allowed]


def _reply_headers(story: Story) -> dict[str, str]:
    """Transparent routing metadata so clients can see which model/provider actually answered."""
    if not story.steps:
        return {}
    answered = story.steps[-1]
    out: dict[str, str] = {"X-ThingPrism-Provider": answered.provider}
    served_model = (
        (story.outcome.model if story.outcome and story.outcome.model else "")
        or answered.model
        or story.model
    )
    if served_model:
        out["X-ThingPrism-Model"] = served_model
    if len(story.steps) > 1 or (answered.model and story.model and answered.model != story.model):
        out["X-ThingPrism-Fallback"] = "true"
    if story.caller.rpm_limit is not None:
        out["X-RateLimit-Limit-Requests"] = str(story.caller.rpm_limit)
    return out


def _tell_asked(story: Story) -> None:
    if not story.shown:
        return
    step = story.steps[-1]
    before = story.steps[-2] if len(story.steps) > 1 else None
    if before is not None and before.left_because is not None:
        why = before.left_because
        TELLING.goes_on_with(story.caller, story.id, before.account_id, step.account_id, why)
    else:
        TELLING.asks(story.caller, story.id, step.account_id)


def _tell_ended(story: Story) -> None:
    """Once, whichever way it ends."""
    if story.ended:
        return
    story.ended = True
    TELLING.ends(
        story.caller,
        story.id,
        story.steps[-1].account_id if story.steps else None,
        story.outcome.tokens if story.outcome is not None else None,
        ok=story.status < 400,
        shown=story.shown,
    )


async def _next(chunks: AsyncIterator[bytes]) -> bytes | None:
    return await anext(chunks, None)


def _failed(session: Session, route: Route, exc: UpstreamFailure) -> None:
    """How long the account rests is decided there, with the same rules as for windows. What is about
    the whole account counts for all of its models. Being refused one model is not: else an application that
    asks for it would take the account away from all the others."""
    whole = exc.kind in ("quota_exhausted", "unauthorized", "forbidden") and not exc.about_model
    accounts.failed(
        session,
        route.account_id,
        "" if whole else route.scope,
        exc.kind,
        utcnow(),
        retry_after=timedelta(seconds=exc.retry_after) if exc.retry_after is not None else None,
        resets_at=exc.resets_at,
    )
