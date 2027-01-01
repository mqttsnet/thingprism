"""Anthropic Messages."""

import copy
from collections.abc import Iterator
from typing import Any

from .chat import FREE_FORM
from .codec import StreamBroken
from .conversation import (
    CallPiece,
    CallStarted,
    Document,
    Event,
    Finish,
    Finished,
    Image,
    Message,
    OutputFormat,
    Part,
    Reply,
    Request,
    Started,
    Text,
    TextPiece,
    Thinking,
    ThinkingPiece,
    Tool,
    ToolCall,
    ToolChoice,
    ToolResult,
    paired,
)
from .errors import RequestError
from .shapes import (
    Protocol,
    arguments,
    decimal,
    effort,
    flag,
    is_sealed,
    items,
    mapping,
    new_id,
    number,
    seal,
    text,
    unseal,
)
from .sse import ServerEvent, dumps, event

_FINISH: dict[str, Finish] = {
    "end_turn": "end",
    "pause_turn": "end",
    "tool_use": "tools",
    "max_tokens": "length",
    "model_context_window_exceeded": "length",
    "stop_sequence": "stop_sequence",
    "refusal": "refusal",
    # The answer did not fit the schema and must not be used.
    "schema_enforcement_failed": "refusal",
}
_FINISH_OUT: dict[Finish, str] = {
    "end": "end_turn",
    "tools": "tool_use",
    "length": "max_tokens",
    "stop_sequence": "stop_sequence",
    "refusal": "refusal",
}
_NOT_CARRIED = ("mcp_servers", "container", "context_management", "thread")
_BILLING_LINE = "x-anthropic-billing-header:"
"""A line that a client puts first for Anthropic's accounting. It is different in every request, so
passed on to another service it would make that service's cache useless."""
CACHE = {"type": "ephemeral"}


class MessagesCodec:
    protocol: Protocol = "messages"

    def addressed(self, body: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        return "/v1/messages", body

    # -------------------------------------------------------------- requests

    def read_request(self, body: dict[str, Any]) -> Request:
        if not items(body.get("messages")):
            raise RequestError("messages: field required", param="messages")
        messages: list[Message] = []
        for message in items(body["messages"]):
            role = message.get("role")
            if role not in ("user", "assistant", "system"):
                raise RequestError(f"messages: unexpected role {role}", param="messages")
            messages.append(Message(role, tuple(_blocks(message.get("content")))))
        dropped = [name for name in _NOT_CARRIED if body.get(name)]
        tools: list[Tool] = []
        for tool in items(body.get("tools")):
            name = text(tool.get("name"))
            if tool.get("type") not in (None, "custom"):
                dropped.append(name or text(tool.get("type")))  # runs at Anthropic, nobody else has it
                continue
            tools.append(
                Tool(
                    name=name,
                    description=text(tool.get("description")),
                    schema=mapping(tool.get("input_schema")),
                    strict=flag(tool.get("strict")),
                    original=name,
                )
            )
        config = mapping(body.get("output_config"))
        choice = mapping(body.get("tool_choice"))
        single = flag(choice.get("disable_parallel_tool_use"))
        return Request(
            model=text(body.get("model")),
            messages=tuple(messages),
            system=_system(body.get("system")),
            tools=tuple(tools),
            tool_choice=_choice(choice, tools),
            parallel_tools=None if single is None else not single,
            max_tokens=number(body.get("max_tokens")),
            temperature=decimal(body.get("temperature")),
            top_p=decimal(body.get("top_p")),
            stop=tuple(s for s in body.get("stop_sequences") or [] if isinstance(s, str)),
            effort=_effort(mapping(body.get("thinking")), config),
            output=_output(mapping(config.get("format")) or mapping(body.get("output_format"))),
            stream=body.get("stream") is True,
            dropped=tuple(dropped),
        )

    def write_request(self, request: Request, *, reasons_back: bool = False) -> dict[str, Any]:
        messages = [
            {"role": message.role, "content": [_write_block(part) for part in message.parts]}
            for message in paired(_spoken(request.messages, reasons_back))
        ]
        messages = [message for message in messages if message["content"]]
        if not messages or messages[0]["role"] != "user":
            messages.insert(0, {"role": "user", "content": [{"type": "text", "text": "."}]})
        body: dict[str, Any] = {"model": request.model, "messages": messages}
        if request.system:
            body["system"] = [{"type": "text", "text": request.system}]
        if request.tools:
            body["tools"] = [_write_tool(tool) for tool in request.tools]
            if (choice := _write_choice(request)) is not None:
                body["tool_choice"] = choice
        _mark_cache(body)
        config: dict[str, Any] = {}
        if request.effort and request.effort != "none":
            body["thinking"] = {"type": "adaptive", "display": "summarized"}
            config["effort"] = {"minimal": "low"}.get(request.effort, request.effort)
        elif request.effort == "none":
            body["thinking"] = {"type": "disabled"}
        if request.output is not None and request.output.schema is not None:
            config["format"] = {"type": "json_schema", "schema": request.output.schema}
        if config:
            body["output_config"] = config
        optional = {
            "max_tokens": request.max_tokens,
            "temperature": min(request.temperature, 1.0) if request.temperature is not None else None,
            "top_p": request.top_p,
            "stop_sequences": list(request.stop) or None,
            "stream": request.stream or None,
        }
        return body | {name: value for name, value in optional.items() if value is not None}

    def clean(self, body: dict[str, Any], *, reasons_back: bool = False) -> dict[str, Any]:
        def without_seal(block: Any) -> Any:
            sealed = mapping(block).get("type") == "thinking" and is_sealed(text(block.get("signature")))
            return block | {"signature": ""} if sealed and reasons_back else block

        def foreign(block: Any) -> bool:
            kind = mapping(block).get("type")
            if kind == "thinking":
                signature = text(block.get("signature"))
                return is_sealed(signature) or (not signature and not reasons_back)
            return kind == "redacted_thinking" and is_sealed(text(block.get("data")))

        found = any(
            foreign(block)
            for message in items(body.get("messages"))
            for block in items(message.get("content"))
        )
        if not found:
            return body
        body = copy.copy(body)
        body["messages"] = [
            {**message, "content": [b for b in map(without_seal, message["content"]) if not foreign(b)]}
            if isinstance(message.get("content"), list)
            else message
            for message in items(body["messages"])
        ]
        body["messages"] = [message for message in body["messages"] if message.get("content")]
        return body

    def only_counts(self, event: ServerEvent) -> bool:
        return False  # counts belong to every stream of this protocol

    # -------------------------------------------------------------- answers

    def reader(self) -> "MessagesReader":
        return MessagesReader()

    def read_reply(self, body: dict[str, Any]) -> Iterator[Event]:
        if body.get("type") == "error" or not isinstance(body.get("content"), list):
            raise StreamBroken(mapping(body.get("error")) or body)
        yield Started(text(body.get("id")), text(body.get("model")))
        count = 0
        for block in items(body["content"]):
            match block.get("type"):
                case "text":
                    yield TextPiece(text(block.get("text")))
                case "thinking":
                    yield ThinkingPiece(
                        text(block.get("thinking")), text(block.get("signature")), origin="messages"
                    )
                case "redacted_thinking":
                    yield ThinkingPiece(hidden=text(block.get("data")), origin="messages")
                case "tool_use":
                    yield CallStarted(count, text(block.get("id")), text(block.get("name")))
                    yield CallPiece(count, dumps(mapping(block.get("input"))))
                    count += 1
        yield Finished(_FINISH.get(text(body.get("stop_reason")), "end"), self.usage_of(body))

    def usage_of(self, body: dict[str, Any]) -> dict[str, Any] | None:
        return mapping(body.get("usage")) or mapping(mapping(body.get("message")).get("usage")) or None

    def writer(self, request: Request) -> "MessagesWriter":
        return MessagesWriter(request)

    def write_reply(self, reply: Reply, request: Request) -> dict[str, Any]:
        content: list[dict[str, Any]] = []
        for part in reply.parts:
            match part:
                case Text(said):
                    content.append({"type": "text", "text": said})
                case Thinking(hidden=hidden, origin=origin) if hidden:
                    content.append({"type": "redacted_thinking", "data": seal(hidden, origin, "messages")})
                case Thinking(thought, signature, _, origin):
                    sealed = seal(signature, origin, "messages")
                    content.append({"type": "thinking", "thinking": thought, "signature": sealed})
                case ToolCall(id, name, raw):
                    content.append({"type": "tool_use", "id": id, "name": name, "input": arguments(raw)})
        return {
            "id": reply.id or new_id("msg"),
            "type": "message",
            "role": "assistant",
            "model": reply.model or request.model,
            "content": content,
            "stop_reason": _FINISH_OUT[reply.finish.reason],
            "stop_sequence": None,
            "usage": _write_usage(reply.finish),
        }

    def write_error(self, status: int, message: str, code: str) -> dict[str, Any]:
        return {"type": "error", "error": {"type": _error_type(status), "message": message, "code": code}}


def _error_type(status: int) -> str:
    known = {
        400: "invalid_request_error",
        401: "authentication_error",
        403: "permission_error",
        404: "not_found_error",
        413: "request_too_large",
        429: "rate_limit_error",
        529: "overloaded_error",
    }
    return known.get(status, "api_error" if status >= 500 else "invalid_request_error")


# ------------------------------------------------------------------ reading requests


def _system(value: Any) -> str:
    blocks = [value] if isinstance(value, str) else [text(block.get("text")) for block in items(value)]
    return "\n\n".join(block for block in blocks if block and not block.startswith(_BILLING_LINE))


def _blocks(content: Any) -> Iterator[Part]:
    if isinstance(content, str):
        if content:
            yield Text(content)
        return
    for block in items(content):
        match block.get("type"):
            case "text":
                if said := text(block.get("text")):
                    yield Text(said)
            case "image":
                source = mapping(block.get("source"))
                yield Image(text(source.get("media_type")), text(source.get("data")), text(source.get("url")))
            case "document":
                source, name = mapping(block.get("source")), text(block.get("title"))
                if source.get("type") == "text":
                    yield Text(f"{name}\n\n{text(source.get('data'))}".strip())
                else:
                    yield Document(
                        text(source.get("media_type")),
                        text(source.get("data")),
                        text(source.get("url")),
                        name,
                    )
            case "tool_use":
                raw = dumps(mapping(block.get("input")))
                yield ToolCall(text(block.get("id")), text(block.get("name")), raw)
            case "tool_result":
                inner = tuple(p for p in _blocks(block.get("content")) if isinstance(p, Text | Image))
                failed = block.get("is_error") is True
                yield ToolResult(text(block.get("tool_use_id")), inner or (Text(""),), failed)
            case "thinking":
                signature, origin = unseal(text(block.get("signature")), "messages")
                yield Thinking(text(block.get("thinking")), signature, "", origin)
            case "redacted_thinking":
                hidden, origin = unseal(text(block.get("data")), "messages")
                yield Thinking(hidden=hidden, origin=origin)
            case _:
                continue  # traces of tools that ran at Anthropic; the text around them says what they found


def _choice(choice: dict[str, Any], tools: list[Tool]) -> ToolChoice | None:
    match choice.get("type"):
        case "auto" | "none" | "any" as kind:
            return kind
        case "tool":
            return next((tool for tool in tools if tool.name == choice.get("name")), None)
    return None


def _effort(thinking: dict[str, Any], config: dict[str, Any]) -> Any:
    if thinking.get("type") == "disabled":
        return "none"
    if wanted := effort(config.get("effort")):
        return wanted
    if thinking.get("type") == "enabled":
        budget = number(thinking.get("budget_tokens")) or 0
        return "low" if budget <= 2048 else "medium" if budget <= 10_000 else "high"
    return "high" if thinking.get("type") == "adaptive" else None


def _output(value: dict[str, Any]) -> OutputFormat | None:
    return OutputFormat(mapping(value.get("schema"))) if value.get("type") == "json_schema" else None


# ------------------------------------------------------------------ writing requests


def _spoken(messages: tuple[Message, ...], reasons_back: bool) -> Iterator[Message]:
    """Instructions in the middle of a conversation, which not every model takes, as text of the user.
    Reasoning without this protocol's own seal is refused, so it stays out, except where the service asks for
    it back as it is."""
    for message in messages:
        if message.role == "system":
            said = "\n\n".join(part.text for part in message.parts if isinstance(part, Text))
            yield Message("user", (Text(f"<system>\n{said}\n</system>"),))
        else:
            kept = tuple(
                part
                for part in message.parts
                if not isinstance(part, Thinking)
                or (part.origin == "messages" and (part.signature or part.hidden))
                or (reasons_back and part.text)
            )
            yield Message(message.role, kept)


def _write_block(part: Part) -> dict[str, Any]:
    match part:
        case Text(said):
            return {"type": "text", "text": said}
        case Image():
            return {"type": "image", "source": _source(part)}
        case Document():
            block: dict[str, Any] = {"type": "document", "source": _source(part)}
            return block | {"title": part.name} if part.name else block
        case Thinking(hidden=hidden) if hidden:
            return {"type": "redacted_thinking", "data": hidden}
        case Thinking(thought, signature, _, origin):
            own = signature if origin == "messages" else ""
            return {"type": "thinking", "thinking": thought, "signature": own}
        case ToolCall(id, name, raw):
            return {"type": "tool_use", "id": id, "name": name, "input": arguments(raw)}
        case ToolResult(call_id, parts, is_error):
            block = {
                "type": "tool_result",
                "tool_use_id": call_id,
                "content": [_write_block(p) for p in parts if not isinstance(p, Text) or p.text],
            }
            return block | {"is_error": True} if is_error else block


def _source(part: Image | Document) -> dict[str, Any]:
    if part.url:
        return {"type": "url", "url": part.url}
    return {"type": "base64", "media_type": part.media_type, "data": part.data}


def _write_tool(tool: Tool) -> dict[str, Any]:
    schema = FREE_FORM if tool.free_form else {"type": "object", **tool.schema}
    out: dict[str, Any] = {"name": tool.name, "input_schema": schema}
    if tool.description:
        out["description"] = tool.description
    if tool.strict and not tool.free_form:
        out["strict"] = True
    return out


def _write_choice(request: Request) -> dict[str, Any] | None:
    choice = request.tool_choice
    out: dict[str, Any] = {"type": "auto"}
    if isinstance(choice, Tool):
        out = {"type": "tool", "name": choice.name}
    elif choice is not None:
        out = {"type": choice}
    if request.parallel_tools is False and out["type"] != "none":
        out["disable_parallel_tool_use"] = True
    return None if choice is None and len(out) == 1 else out


def _mark_cache(body: dict[str, Any]) -> None:
    """Without these marks nothing is cached, and every step of an agent would pay for the whole
    conversation again. Four are allowed: tools, instructions and the last two messages of the user."""
    if tools := body.get("tools"):
        tools[-1]["cache_control"] = CACHE
    if system := body.get("system"):
        system[-1]["cache_control"] = CACHE
    asked = [message for message in body["messages"] if message["role"] == "user"]
    for message in asked[-2:]:
        message["content"][-1]["cache_control"] = CACHE


# ------------------------------------------------------------------ streams


class MessagesReader:
    def __init__(self) -> None:
        self._usage: dict[str, Any] = {}
        self._reason = ""
        self._calls: dict[int, int] = {}
        self._over = False

    def feed(self, event: ServerEvent) -> Iterator[Event]:
        data = event.json() or {}
        index = number(data.get("index")) or 0
        match data.get("type"):
            case "error":
                raise StreamBroken(mapping(data.get("error")))
            case "message_start":
                message = mapping(data.get("message"))
                self._count(message)
                yield Started(text(message.get("id")), text(message.get("model")))
            case "content_block_start":
                block = mapping(data.get("content_block"))
                match block.get("type"):
                    case "tool_use":
                        self._calls[index] = place = len(self._calls)
                        yield CallStarted(place, text(block.get("id")), text(block.get("name")))
                        if given := mapping(block.get("input")):
                            yield CallPiece(place, dumps(given))
                    case "redacted_thinking":
                        yield ThinkingPiece(hidden=text(block.get("data")), origin="messages")
                    case "text" if text(block.get("text")):
                        yield TextPiece(block["text"])
            case "content_block_delta":
                yield from self._delta(index, mapping(data.get("delta")))
            case "message_delta":
                self._count(data)
                self._reason = text(mapping(data.get("delta")).get("stop_reason")) or self._reason
            case "message_stop":
                self._over = True

    def _delta(self, index: int, delta: dict[str, Any]) -> Iterator[Event]:
        match delta.get("type"):
            case "text_delta":
                yield TextPiece(text(delta.get("text")))
            case "thinking_delta":
                yield ThinkingPiece(text(delta.get("thinking")), origin="messages")
            case "signature_delta":
                yield ThinkingPiece(signature=text(delta.get("signature")), origin="messages")
            case "input_json_delta" if index in self._calls:
                yield CallPiece(self._calls[index], text(delta.get("partial_json")))

    def _count(self, holder: dict[str, Any]) -> None:
        """The start has the input, the end has the output and sometimes everything again."""
        self._usage |= {k: v for k, v in mapping(holder.get("usage")).items() if v is not None}

    def finish(self) -> Iterator[Event]:
        if not (self._over or self._reason):
            raise StreamBroken({"message": "the stream ended before the answer was complete"})
        yield Finished(_FINISH.get(self._reason, "end"), self._usage or None)


class MessagesWriter:
    """Blocks come strictly one after the other: a new one closes the one before."""

    def __init__(self, request: Request) -> None:
        self._request = request
        self._index = -1
        self._open = ""

    def write(self, event_: Event, /) -> bytes:
        match event_:
            case Started(id, model):
                message = {
                    "id": id or new_id("msg"),
                    "type": "message",
                    "role": "assistant",
                    "model": model or self._request.model,
                    "content": [],
                    "stop_reason": None,
                    "stop_sequence": None,
                    "usage": {"input_tokens": 0, "output_tokens": 0},
                }
                return _event({"type": "message_start", "message": message})
            case TextPiece(said):
                out = b"" if self._open == "text" else self._begin("text", {"type": "text", "text": ""})
                return out + self._delta({"type": "text_delta", "text": said})
            case ThinkingPiece(hidden=hidden, origin=origin) if hidden:
                block = {"type": "redacted_thinking", "data": seal(hidden, origin, "messages")}
                return self._begin("hidden", block)
            case ThinkingPiece(thought, signature, _, origin):
                return self._think(thought, seal(signature, origin, "messages"))
            case CallStarted(index, id, name):
                block = {"type": "tool_use", "id": id, "name": name, "input": {}}
                return self._begin(f"call {index}", block)
            case CallPiece(_, piece):
                return self._delta({"type": "input_json_delta", "partial_json": piece})
            case Finished(reason):
                delta = {"stop_reason": _FINISH_OUT[reason], "stop_sequence": None}
                last = {"type": "message_delta", "delta": delta, "usage": _write_usage(event_)}
                return self._end() + _event(last) + _event({"type": "message_stop"})

    def fail(self, message: str, code: str) -> bytes:
        error = {"type": "api_error", "message": message, "code": code}
        return _event({"type": "error", "error": error})

    def _think(self, thought: str, signature: str) -> bytes:
        out = b""
        if self._open != "thinking":
            out = self._begin("thinking", {"type": "thinking", "thinking": "", "signature": ""})
        if thought:
            out += self._delta({"type": "thinking_delta", "thinking": thought})
        if signature:
            out += self._delta({"type": "signature_delta", "signature": signature}) + self._end()
        return out

    def _begin(self, kind: str, block: dict[str, Any]) -> bytes:
        out = self._end()
        self._index += 1
        self._open = kind
        return out + _event({"type": "content_block_start", "index": self._index, "content_block": block})

    def _delta(self, delta: dict[str, Any]) -> bytes:
        return _event({"type": "content_block_delta", "index": self._index, "delta": delta})

    def _end(self) -> bytes:
        if not self._open:
            return b""
        self._open = ""
        return _event({"type": "content_block_stop", "index": self._index})


def _event(data: dict[str, Any]) -> bytes:
    return event(data, data["type"])


def _write_usage(finish: Finished) -> dict[str, Any]:
    count = finish.tokens
    if count is None:
        return {"input_tokens": 0, "output_tokens": 0}  # the protocol has no way to say "unknown"
    return {
        "input_tokens": count.input,
        "cache_creation_input_tokens": count.cache_write,
        "cache_read_input_tokens": count.cache_read,
        "output_tokens": count.output,
    }
