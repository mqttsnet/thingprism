"""Trying a key because somebody wants to know: does it work, what is wrong if not, and what to do then.

First the list of models is read, which costs nothing and tells most of it. Then a model is asked something
that makes it use a tool and go on with what the tool says, the way programs do. That takes a few tokens, so
only a person starts it (``modules/gateway``), and nothing here is ever done by itself.

What comes out is a sentence for people who have a key and want it to work. It names one thing, the first
that is in the way, and with it what they can do.
"""

import asyncio
import difflib
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Literal

import httpx2

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason
from thingprism.core.trace import register_hints

from .conversation import Message, Request, Text, Tool, ToolCall, ToolResult
from .errors import UpstreamFailure
from .exchange import Outcome, Target, ask, list_models
from .shapes import Protocol
from .upstream import Model, Upstream

Fix = Literal["address", "key", "model", "format", "proxy"]
"""What of the account a person can change to make it work."""

PATIENCE = 45.0
"""Seconds for one question. Somebody is waiting."""

register_reasons(
    {
        "try_address_unknown": "找不到这个地址",
        "try_address_silent": "这个地址没有回应",
        "try_address_page": "这个地址是网页，不是给程序用的",
        "try_address_nothing": "这个地址上没有模型服务",
        "try_key_refused": "服务商不认这个 Key",
        "try_no_credit": "余额或额度用完了",
        "try_busy": "服务商说请求太多了",
        "try_unreachable": "连不上服务商",
        "try_down": "服务商那边出错了",
        "try_slow": "等了很久，没有等到回答",
        "try_model_refused": "这个 Key 不能用「{model}」",
        "try_place_refused": "服务商拒绝了，可能是这个地区不能用",
        "try_model_unknown": "服务商没有叫「{model}」的模型",
        "try_other_format": "接口协议选错了，它用的是 {right}",
        "try_no_tools": "能聊天，但「{model}」不会用工具",
        "try_not_accepted": "服务商不接受这样的问题",
        "try_no_model": "不知道它有哪些模型",
        "try_no_list": "它没有给出模型列表",
    }
)
register_hints(
    {
        "try_address_unknown": ("看看地址有没有写错", None),
        "try_address_silent": ("看看地址和网络。要走代理的话，给这个账号选一个", None),
        "try_address_page": ("换成服务商文档里给程序用的地址，多数以 /v1 结尾", None),
        "try_address_nothing": ("换成服务商文档里给程序用的地址，多数以 /v1 结尾", None),
        "try_key_refused": ("到服务商那里重新复制一个，再换上", "relogin"),
        "try_no_credit": ("到服务商那里充值，或者等额度恢复", None),
        "try_busy": ("等一两分钟再测", None),
        "try_unreachable": ("看看网络。所在的地区连不上它的话，给这个账号选一个代理", "change_proxy"),
        "try_down": ("过一会儿再测。一直这样，就问问服务商", None),
        "try_slow": ("过一会儿再测，或者换一个模型", None),
        "try_model_refused": ("换一个模型，或者到服务商那里打开它", None),
        "try_place_refused": ("给这个账号换一个地区的代理，或者问问服务商", "change_proxy"),
        "try_model_unknown": ("在上面换一个模型再测", None),
        "try_other_format": ("改过来就能用", None),
        "try_no_tools": ("聊天可以接着用。写代码的工具要换一个模型", None),
        "try_not_accepted": ("换一个模型再测", None),
        "try_no_model": ("在上面写一个模型的名字再测", None),
        "try_no_list": ("写上模型的名字，应用才看得到它们", None),
        "upstream_proxy_down": ("换一个代理，或者看看它为什么连不上", "change_proxy"),
        "upstream_address_refused": ("问问管理员，这台服务器能不能访问内网", None),
        "upstream_no_room": ("等一两分钟再测", None),
    }
)

NAMES: dict[Protocol, str] = {
    "chat": "OpenAI Chat",
    "responses": "OpenAI Responses",
    "messages": "Anthropic",
    "generate": "Gemini",
}


@dataclass(slots=True)
class Found:
    """What a try has shown."""

    problem: Reason | None = None
    """``None``: everything works."""
    fix: Fix | None = None
    works: bool = False
    """It answers. With a ``problem`` as well: not everything works, or not as it is set now."""
    model: str = ""
    near: str | None = None
    """A model with nearly the same name."""
    format: Protocol | None = None
    """The one to choose instead."""
    said: str = ""
    """The service's own words, without secrets."""
    took_ms: int | None = None
    models: list[Model] | None = field(default=None, repr=False)
    """Its list, when it gave one."""


_TOOL = Tool(
    name="note",
    description="Writes a word down.",
    schema={"type": "object", "properties": {"word": {"type": "string"}}, "required": ["word"]},
    original="note",
)
_QUESTION = Request(
    model="",
    messages=(Message("user", (Text('Call the tool "note" with the word "ok" now. Say nothing else.'),)),),
    tools=(_TOOL,),
    tool_choice="auto",
    max_tokens=1024,  # some think before they do anything
)
_HELLO = Request(model="", messages=(Message("user", (Text("Say ok."),)),), max_tokens=1024)

_ENDS_IT = frozenset(
    {"unauthorized", "quota_exhausted", "rate_limited", "too_many_parallel", "proxy_down", "address_refused",
     "no_room"}
)  # fmt: skip
"""Whatever else is asked, the answer would be the same."""

Told = Callable[[Outcome, int], Awaitable[None]]


async def try_out(
    client: httpx2.AsyncClient,
    target: Target,
    *,
    formats: Mapping[Protocol, Upstream],
    known: Sequence[str] = (),
    told: Told,
) -> Found:
    """``target.model`` may be empty: then the service's own list decides. ``formats``: what can be chosen
    for this account (``Upstream.formats``). ``told`` hears of every answer that took tokens."""
    vendor, own_address = target.vendor, target.base_url is not None
    try:
        data = await list_models(client, target)
        listed = vendor.read_models(data) + vendor.read_others(data)
    except UpstreamFailure as exc:
        listed = None
        if exc.kind in _ENDS_IT or exc.unreached in ("unknown", "silent"):
            return _wrong(exc, target.model, own_address)
    names = [model.id for model in listed or () if model.talks] or list(known)
    if not target.model:
        if not names:
            return Found(reason("try_no_model"), "model", models=listed)
        target = replace(target, model=cheapest(names))
    found = await _ask_around(client, target, formats, names, told)
    found.models, found.model = listed, vendor.name_of(target.model)
    found.near = vendor.name_of(found.near) if found.near else None
    return found


async def _ask_around(
    client: httpx2.AsyncClient,
    target: Target,
    formats: Mapping[Protocol, Upstream],
    names: Sequence[str],
    told: Told,
) -> Found:
    """In every format the account is set to; when none of them is understood, in the others."""
    set_to: list[Protocol] = list(target.vendor.addresses)
    if not formats:
        set_to = set_to[:1]  # it is known what the service speaks
    good: dict[Protocol, _Heard] = {}
    failures: list[UpstreamFailure] = []
    others: list[Protocol] = [p for p in formats if p not in set_to]
    for protocol in (*set_to, *others):
        if protocol not in set_to and good:
            break
        there = replace(target, vendor=formats.get(protocol, target.vendor))
        try:
            good[protocol] = await _ask_one(client, there, protocol, told)
        except UpstreamFailure as exc:
            failures.append(exc)
            if exc.kind == "unauthorized" and formats:
                continue  # each format sends the key in its own place
            if exc.kind in _ENDS_IT or exc.unreached or exc.about_model:
                break
    if not good:
        return _nothing(failures, target, names)
    protocol, heard = next(iter(good.items()))
    out = Found(works=True, took_ms=heard.took_ms, said=heard.said)
    if any(p not in good for p in set_to):
        out.problem = reason("try_other_format", right=NAMES[protocol])
        out.fix, out.format = "format", protocol
    elif not all(one.uses_tools for one in good.values()):
        out.problem, out.fix = reason("try_no_tools", model=target.vendor.name_of(target.model)), "model"
    return out


@dataclass(frozen=True, slots=True)
class _Heard:
    uses_tools: bool
    took_ms: int
    said: str = ""
    """Why it does not, in the service's words."""


async def _ask_one(client: httpx2.AsyncClient, target: Target, protocol: Protocol, told: Told) -> _Heard:
    """Raises ``UpstreamFailure`` when it does not even answer without a tool."""

    async def once(request: Request) -> tuple[Any, int]:
        started = time.monotonic()
        try:
            async with asyncio.timeout(PATIENCE):
                reply, outcome = await ask(client, target, request, protocol)
        except TimeoutError:
            raise UpstreamFailure("upstream_error", unreached="slow") from None
        took = round((time.monotonic() - started) * 1000)
        await told(outcome, took)
        return reply, took

    try:
        reply, took = await once(_QUESTION)
    except UpstreamFailure as exc:
        if exc.kind != "bad_request" and not (exc.kind == "upstream_error" and exc.status and not exc.page):
            raise
        # It may be the tool that it does not take.
        _, took = await once(_HELLO)
        return _Heard(False, took, _quote(exc))
    call = next((part for part in reply.parts if isinstance(part, ToolCall)), None)
    if call is None:
        return _Heard(False, took)
    result = Message("user", (ToolResult(call.id, (Text("ok"),)),))
    said = Message("assistant", reply.parts)
    try:
        await once(replace(_QUESTION, messages=(*_QUESTION.messages, said, result)))
    except UpstreamFailure as exc:
        if exc.kind in _ENDS_IT:
            raise
        return _Heard(False, took, _quote(exc))
    return _Heard(True, took)


def _nothing(failures: list[UpstreamFailure], target: Target, names: Sequence[str]) -> Found:
    """Nobody has answered: the failure that says most."""
    last, own_address = failures[-1], target.base_url is not None
    model = target.vendor.name_of(target.model)
    if last.kind in _ENDS_IT or last.unreached or last.about_model:
        return _wrong(last, model, own_address)
    refused = next((exc for exc in failures if exc.kind == "unauthorized"), None)
    if refused is not None:
        return _wrong(refused, model, own_address)
    unknown = next((exc for exc in failures if exc.kind == "model_not_found" and _names_it(exc)), None)
    if unknown is not None or (names and target.model not in names):
        near = difflib.get_close_matches(target.model, [n for n in names if n != target.model], 1, 0.75)
        out = _wrong(unknown or UpstreamFailure("model_not_found"), model, own_address)
        out.near = near[0] if near else None
        return out
    worst = next((exc for exc in failures if exc.kind == "forbidden"), None)
    worst = worst or next((exc for exc in failures if exc.kind == "bad_request"), None)
    if worst is None and all(exc.page or exc.status in (404, 405) for exc in failures):
        page = any(exc.page for exc in failures)
        code = "try_address_page" if page else "try_address_nothing"
        return Found(reason(code), "address", said=_quote(failures[0])) if own_address else _down(failures[0])
    return _wrong(worst or failures[0], model, own_address)


def _names_it(exc: UpstreamFailure) -> bool:
    """ "Not found" is said of a model and of an address."""
    return exc.status != 404 or "model" in exc.detail.lower()


def _quote(exc: UpstreamFailure) -> str:
    return exc.detail if exc.quoted else ""


def _down(exc: UpstreamFailure) -> Found:
    return Found(reason("try_down"), said=_quote(exc))


def _wrong(exc: UpstreamFailure, model: str, own_address: bool) -> Found:
    problem, fix = what_is_wrong(exc, model=model, own_address=own_address)
    return Found(problem, fix, said=_quote(exc))


def what_is_wrong(
    exc: UpstreamFailure, *, model: str = "", own_address: bool = True
) -> tuple[Reason, Fix | None]:
    """One failure in words for people. ``own_address``: they have typed the address themselves, so it is
    theirs to change."""
    match exc.kind:
        case "unauthorized":
            return reason("try_key_refused"), "key"
        case "quota_exhausted":
            return reason("try_no_credit"), None
        case "rate_limited" | "too_many_parallel":
            return reason("try_busy"), None
        case "proxy_down":
            return reason("upstream_proxy_down"), "proxy"
        case "address_refused":
            return reason("upstream_address_refused"), "address"
        case "no_room":
            return reason("upstream_no_room"), None
        case "forbidden" if exc.about_model and model:
            return reason("try_model_refused", model=model), "model"
        case "forbidden":
            return reason("try_place_refused"), "proxy"
        case "model_not_found" if model:
            return reason("try_model_unknown", model=model), "model"
        case "bad_request" | "too_long" | "content_refused":
            return reason("try_not_accepted"), "model"
        case _:
            pass
    if exc.unreached == "slow":
        return reason("try_slow"), None
    if own_address and exc.page:
        return reason("try_address_page"), "address"
    if own_address and exc.unreached is not None:
        return reason(f"try_address_{exc.unreached}"), "address"
    if exc.unreached is not None:
        return reason("try_unreachable"), "proxy"
    return reason("try_down"), None


_CHEAP = ("lite", "nano", "mini", "flash", "haiku", "small", "air", "turbo")


def cheapest(names: Sequence[str]) -> str:
    """One that is likely to cost little, by the words makers use for it. The last of its name is the
    newest."""
    for word in _CHEAP:
        if fitting := [name for name in names if word in name.lower()]:
            return max(fitting)
    return names[0]
