"""An API key before anybody adds it: which models it has, and whether one of them works.

Somebody has a key and wants to know first what is behind it. So nothing here is kept: no account, no key, no
list. What a test takes is the vendor's to count, as there is no account it could be counted for.
"""

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from sqlalchemy.orm import Session

from thingprism.core.crypto import SecretBox
from thingprism.core.errors import AppError, Conflict
from thingprism.core.reasons import reason
from thingprism.core.schemas import Reason
from thingprism.core.trace import help_with
from thingprism.integrations.llm import Found, Protocol, Target, Upstream, read_list, try_out
from thingprism.integrations.llm.exchange import Outcome
from thingprism.integrations.providers.vendors import maker_of
from thingprism.integrations.proxies import ProxyEndpoint
from thingprism.modules.accounts import service as accounts
from thingprism.modules.proxies import service as proxies
from thingprism.modules.workspace.service import WorkspaceContext

from .schemas import GatewayTestOut, UnsavedKeyIn, UnsavedKeyOut, UnsavedModel
from .serving import Gateway, answer_of


@dataclass(frozen=True, slots=True)
class _Way:
    target: Target
    proxy: ProxyEndpoint | None
    formats: Mapping[Protocol, Upstream]


def _way(
    session: Session, ctx: WorkspaceContext, box: SecretBox, data: UnsavedKeyIn, model: str
) -> _Way | Found:
    """Just what an account with these settings would do. Raises where it could not be added either. A proxy
    that cannot be used is an answer, like everything else that is in the way."""
    found = accounts.provider(data.provider)
    if found.gateway is None:
        raise Conflict("这一家不支持这种登录方式", code="sign_in_method_unsupported")
    base_url = accounts.address(data.base_url)
    if found.descriptor.needs_base_url and base_url is None:
        raise AppError("请填写服务地址", code="base_url_missing")
    options = accounts.checked_options(found, data.options)
    proxy, proxy_id = None, accounts.chosen_proxy(session, ctx.workspace_id, data)
    if proxy_id is not None:
        proxies.visible(session, ctx, proxy_id)
        try:
            proxy = proxies.endpoint(session, box, proxy_id)
        except Conflict as exc:
            return Found(Reason(code=exc.code, text=exc.message, params=exc.params), "proxy", model=model)
    target = Target(found.gateway.configured(options), model, data.api_key.strip(), base_url)
    return _Way(target, proxy, found.gateway.formats(options))


async def read(gateway: Gateway, ctx: WorkspaceContext, data: UnsavedKeyIn) -> UnsavedKeyOut:
    """The list of models, which costs nothing. A service without one says nothing about the key."""
    way = await gateway.with_session(lambda session: _way(session, ctx, gateway.box, data, ""))
    if isinstance(way, Found):
        listed, wrong = None, way
    else:
        async with gateway.new_client(way.proxy) as client:
            listed, wrong = await read_list(client, way.target)
    if listed is None and wrong is None:
        nothing = reason("try_no_list")
        return UnsavedKeyOut(listed=False, problem=nothing, help=help_with(nothing))
    return UnsavedKeyOut(
        listed=bool(listed),
        models=[
            UnsavedModel(name=m.id, maker=maker.id if (maker := maker_of(m.name)) else None, makes=m.makes)
            for m in listed or ()
            if m.talks or m.makes is not None
        ],
        problem=wrong.problem if wrong else None,
        help=help_with(wrong.problem) if wrong else None,
        fix=wrong.fix if wrong else None,
        said=wrong.said if wrong else "",
    )


Answers = Callable[[int], Awaitable[None]]


async def prepare(
    gateway: Gateway, ctx: WorkspaceContext, data: UnsavedKeyIn, model: str | None
) -> Callable[[Answers], Awaitable[GatewayTestOut]]:
    """A test that can be followed. Settings that are wrong are refused here: once it is told line by line,
    there is no way left to refuse it."""
    way = await gateway.with_session(lambda session: _way(session, ctx, gateway.box, data, model or ""))
    return lambda answers: _test(gateway, way, answers)


async def _test(gateway: Gateway, way: _Way | Found, answers: Answers) -> GatewayTestOut:
    """The same as for an account, in the same words."""
    if isinstance(way, Found):
        return answer_of(way, None)

    async def told(_outcome: Outcome, _took: int) -> None:
        """Nobody here to count it for."""

    async with gateway.new_client(way.proxy) as client:
        found = await try_out(client, way.target, formats=way.formats, told=told, answers=answers)
    return answer_of(found, None)
