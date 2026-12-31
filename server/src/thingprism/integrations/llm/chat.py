"""OpenAI Chat Completions, the protocol most services and applications speak."""

import json
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any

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
    decimal,
    document,
    effort,
    flag,
    image,
    image_address,
    items,
    mapping,
    new_id,
    number,
    text,
)
from .sse import ServerEvent, dumps, event

_FINISH: dict[str, Finish] = {
    "stop": "end",
    "length": "length",
    "tool_calls": "tools",
    "function_call": "tools",
    "content_filter": "refusal",
}
_FINISH_OUT: dict[Finish, str] = {
    "end": "stop",
    "tools": "tool_calls",
    "length": "length",
    "stop_sequence": "stop",
    "refusal": "content_filter",
}
_NOT_CARRIED = ("audio", "modalities", "prediction", "logprobs", "web_search_options", "functions")
FREE_FORM = {
    "type": "object",
    "properties": {"input": {"type": "string", "description": "The whole input of the tool, as plain text."}},
    "required": ["input"],
}


class ChatCodec:
    protocol: Protocol = "chat"

    def addressed(self, body: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        return "/chat/completions", body

    # -------------------------------------------------------------- requests

    def read_request(self, body: dict[str, Any]) -> Request:
        if not items(body.get("messages")):
            raise RequestError("messages must be a non-empty array", param="messages")
        system: list[str] = []
        messages: list[Message] = []
        for message in items(body["messages"]):
            role = message.get("role")
            if role in ("system", "developer"):
                content = _plain(message.get("content"))
                if messages:
                    messages.append(Message("system", (Text(content),)))
                else:
                    system.append(content)
            elif role == "assistant":
                messages.append(Message("assistant", tuple(_said(message))))
            elif role == "tool":
                result = ToolResult(text(message.get("tool_call_id")), _result(message.get("content")))
                messages.append(Message("user", (result,)))
            elif role == "user":
                messages.append(Message("user", tuple(_parts(message.get("content")))))
            else:
                raise RequestError(f"unknown role: {role}", param="messages")
        tools = tuple(_tools(body.get("tools")))
        return Request(
            model=text(body.get("model")),
            messages=tuple(messages),
            system="\n\n".join(part for part in system if part),
            tools=tools,
            tool_choice=_choice(body.get("tool_choice"), tools),
            parallel_tools=flag(body.get("parallel_tool_calls")),
            max_tokens=number(body.get("max_completion_tokens")) or number(body.get("max_tokens")),
            temperature=decimal(body.get("temperature")),
            top_p=decimal(body.get("top_p")),
            stop=_stop(body.get("stop")),
            effort=effort(body.get("reasoning_effort"))
            or effort(mapping(body.get("reasoning")).get("effort")),
            output=_output(body.get("response_format")),
            stream=body.get("stream") is True,
            wants_usage=mapping(body.get("stream_options")).get("include_usage") is True,
            dropped=tuple(name for name in _NOT_CARRIED if body.get(name)),
        )

    def write_request(self, request: Request, *, reasons_back: bool = False) -> dict[str, Any]:
        del reasons_back
        messages: list[dict[str, Any]] = []
        if request.system:
            messages.append({"role": "system", "content": request.system})
        for message in paired(request.messages):
            if message.role == "assistant":
                messages.append(_write_assistant(message.parts))
            elif message.role == "system":
                messages.append({"role": "system", "content": _joined(message.parts)})
            else:
                messages += _write_user(message.parts)
        body: dict[str, Any] = {"model": request.model, "messages": messages}
        if request.tools:
            body["tools"] = [_write_tool(tool) for tool in request.tools]
            if request.tool_choice is not None:
                body["tool_choice"] = _write_choice(request.tool_choice)
            if request.parallel_tools is not None:
                body["parallel_tool_calls"] = request.parallel_tools
        _put(
            body,
            max_tokens=request.max_tokens,
            temperature=request.temperature,
            top_p=request.top_p,
            stop=list(request.stop) or None,
            reasoning_effort=request.effort,
            response_format=_write_output(request.output),
        )
        if request.stream:
            body |= {"stream": True, "stream_options": {"include_usage": True}}
        return body

    def clean(self, body: dict[str, Any], *, reasons_back: bool = False) -> dict[str, Any]:
        del reasons_back
        return body  # nothing here comes sealed from another protocol

    def only_counts(self, event: ServerEvent) -> bool:
        data = event.json() or {}
        return bool(data.get("usage")) and not data.get("choices") and "error" not in data

    # -------------------------------------------------------------- answers

    def reader(self) -> "ChatReader":
        return ChatReader()

    def read_reply(self, body: dict[str, Any]) -> Iterator[Event]:
        choice = next(iter(items(body.get("choices"))), None)
        if choice is None:
            raise StreamBroken(mapping(body.get("error")) or body)
        yield Started(text(body.get("id")), text(body.get("model")))
        message = mapping(choice.get("message"))
        if thought := text(message.get("reasoning_content")) or text(message.get("reasoning")):
            yield ThinkingPiece(thought)
        if said := _plain(message.get("content")) or text(message.get("refusal")):
            yield TextPiece(said)
        calls = items(message.get("tool_calls"))
        for index, call in enumerate(calls):
            function = mapping(call.get("function"))
            id = text(call.get("id")) or new_id("call")
            yield from _extra_of(id, call)
            yield CallStarted(index, id, text(function.get("name")))
            yield CallPiece(index, _arguments(function.get("arguments")))
        yield Finished(_finish(choice.get("finish_reason"), bool(calls)), self.usage_of(body))

    def usage_of(self, body: dict[str, Any]) -> dict[str, Any] | None:
        return mapping(body.get("usage")) or None

    def writer(self, request: Request) -> "ChatWriter":
        return ChatWriter(request)

    def write_reply(self, reply: Reply, request: Request) -> dict[str, Any]:
        message: dict[str, Any] = {"role": "assistant", "content": None}
        said = "".join(part.text for part in reply.parts if isinstance(part, Text))
        thought = "\n\n".join(part.text for part in reply.parts if isinstance(part, Thinking) and part.text)
        calls = [part for part in reply.parts if isinstance(part, ToolCall)]
        if said or not calls:
            message["content"] = said
        if thought:
            message["reasoning_content"] = thought
        if calls:
            message["tool_calls"] = [_write_call(call) for call in calls]
        body: dict[str, Any] = {
            "id": reply.id or new_id("chatcmpl"),
            "object": "chat.completion",
            "created": int(time.time()),
            "model": reply.model or request.model,
            "choices": [{"index": 0, "message": message, "finish_reason": _FINISH_OUT[reply.finish.reason]}],
        }
        if usage := _write_usage(reply.finish):
            body["usage"] = usage
        return body

    def write_error(self, status: int, message: str, code: str) -> dict[str, Any]:
        kind = {401: "authentication_error", 429: "rate_limit_error"}.get(status)
        kind = kind or ("invalid_request_error" if status < 500 else "server_error")
        return {"error": {"message": message, "type": kind, "param": None, "code": code}}


# ------------------------------------------------------------------ reading requests


def _plain(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "\n\n".join(text(part.get("text")) for part in items(content) if text(part.get("text")))


def _parts(content: Any) -> Iterator[Part]:
    if isinstance(content, str):
        if content:
            yield Text(content)
        return
    for part in items(content):
        match part.get("type"):
            case "text" if text(part.get("text")):
                yield Text(part["text"])
            case "image_url":
                source = part.get("image_url")
                yield image(text(source) or text(mapping(source).get("url")))
            case "file":
                file = mapping(part.get("file"))
                if not (data := text(file.get("file_data"))):
                    raise RequestError("files have to be sent with their data", param="messages")
                yield document(data, text(file.get("filename")))
            case "text" | None:
                continue
            case kind:
                raise RequestError(f"content of type {kind} is not supported here", param="messages")


def _result(content: Any) -> tuple[Text | Image, ...]:
    found = tuple(part for part in _parts(content) if isinstance(part, Text | Image))
    return found or (Text(""),)


def _said(message: dict[str, Any]) -> Iterator[Part]:
    if thought := text(message.get("reasoning_content")) or text(message.get("reasoning")):
        yield Thinking(thought)
    if said := _plain(message.get("content")) or text(message.get("refusal")):
        yield Text(said)
    for call in items(message.get("tool_calls")):
        function = mapping(call.get("function"))
        yield ToolCall(
            text(call.get("id")), text(function.get("name")), _arguments(function.get("arguments"))
        )


def _arguments(value: Any) -> str:
    """Text by the book; some services send the object itself."""
    if isinstance(value, dict):
        return dumps(value)
    return text(value)


def _tools(value: Any) -> Iterator[Tool]:
    for tool in items(value):
        if tool.get("type") != "function":
            raise RequestError(f"tools of type {tool.get('type')} are not supported here", param="tools")
        function = mapping(tool.get("function"))
        name = text(function.get("name"))
        yield Tool(
            name=name,
            description=text(function.get("description")),
            schema=mapping(function.get("parameters")),
            strict=flag(function.get("strict")),
            original=name,
        )


def _choice(value: Any, tools: tuple[Tool, ...]) -> ToolChoice | None:
    if value in ("auto", "none"):
        return value
    if value == "required":
        return "any"
    name = text(mapping(mapping(value).get("function")).get("name"))
    return next((tool for tool in tools if tool.name == name), None)


def _stop(value: Any) -> tuple[str, ...]:
    if isinstance(value, str):
        return (value,)
    return tuple(item for item in value if isinstance(item, str)) if isinstance(value, list) else ()


def _output(value: Any) -> OutputFormat | None:
    match mapping(value).get("type"):
        case "json_object":
            return OutputFormat()
        case "json_schema":
            shape = mapping(value["json_schema"])
            return OutputFormat(
                mapping(shape.get("schema")), text(shape.get("name")) or "answer", flag(shape.get("strict"))
            )
    return None


# ------------------------------------------------------------------ writing requests


def _put(body: dict[str, Any], **values: Any) -> None:
    body |= {name: value for name, value in values.items() if value is not None}


def _joined(parts: tuple[Part, ...]) -> str:
    return "\n\n".join(part.text for part in parts if isinstance(part, Text))


def _write_assistant(parts: tuple[Part, ...]) -> dict[str, Any]:
    calls = [part for part in parts if isinstance(part, ToolCall)]
    said = "".join(part.text for part in parts if isinstance(part, Text))
    message: dict[str, Any] = {"role": "assistant", "content": said or (None if calls else "")}
    if thought := "\n\n".join(part.text for part in parts if isinstance(part, Thinking) and part.text):
        message["reasoning_content"] = thought
    if calls:
        extras = _extras(parts)
        message["tool_calls"] = [_write_call(call) | extras.get(call.id, {}) for call in calls]
    return message


# ------------------------------------------------------------------ what a service hangs on a call

_EXTRA = "extra_content"
"""Some services seal a call of a tool in this field and want it back with the history. A client of
another protocol has no place for it, so it travels as hidden reasoning, which every client returns."""


def _extra_of(id: str, call: dict[str, Any]) -> Iterator[ThinkingPiece]:
    if extra := mapping(call.get(_EXTRA)):
        yield ThinkingPiece(hidden=dumps({"call": id, _EXTRA: extra}), origin="chat")


def _extras(parts: tuple[Part, ...]) -> dict[str, dict[str, Any]]:
    """By the id of the call."""
    found: dict[str, dict[str, Any]] = {}
    for part in parts:
        if isinstance(part, Thinking) and part.hidden and part.origin == "chat":
            try:
                data = mapping(json.loads(part.hidden))
            except ValueError:
                continue
            if extra := mapping(data.get(_EXTRA)):
                found[text(data.get("call"))] = {_EXTRA: extra}
    return found


def _write_call(call: ToolCall) -> dict[str, Any]:
    function = {"name": call.name, "arguments": call.arguments or "{}"}
    return {"id": call.id, "type": "function", "function": function}


def _write_user(parts: tuple[Part, ...]) -> list[dict[str, Any]]:
    """Results of tools are messages of their own and hold only text; pictures in them follow with
    the user's words."""
    messages: list[dict[str, Any]] = []
    rest: list[Part] = []
    for part in parts:
        if isinstance(part, ToolResult):
            pictures = [p for p in part.parts if isinstance(p, Image)]
            said = _joined(part.parts) or ("（见下面的图片）" if pictures else "")
            if part.is_error:
                said = f"Error: {said}"
            messages.append({"role": "tool", "tool_call_id": part.call_id, "content": said})
            rest += pictures
        else:
            rest.append(part)
    if rest:
        messages.append({"role": "user", "content": _write_content(rest)})
    return messages


def _write_content(parts: list[Part]) -> str | list[dict[str, Any]]:
    if all(isinstance(part, Text) for part in parts):
        return _joined(tuple(parts))  # some services take a list only for pictures
    content: list[dict[str, Any]] = []
    for part in parts:
        if isinstance(part, Text):
            content.append({"type": "text", "text": part.text})
        elif isinstance(part, Image):
            content.append({"type": "image_url", "image_url": {"url": image_address(part)}})
        elif isinstance(part, Document):
            address = part.url or f"data:{part.media_type};base64,{part.data}"
            file = {"filename": part.name or "document.pdf", "file_data": address}
            content.append({"type": "file", "file": file})
    return content


def _write_tool(tool: Tool) -> dict[str, Any]:
    function: dict[str, Any] = {
        "name": tool.name,
        "description": tool.description,
        "parameters": FREE_FORM if tool.free_form else tool.schema or {"type": "object", "properties": {}},
    }
    if tool.strict is not None and not tool.free_form:
        function["strict"] = tool.strict
    return {"type": "function", "function": function}


def _write_choice(choice: ToolChoice) -> Any:
    if isinstance(choice, Tool):
        return {"type": "function", "function": {"name": choice.name}}
    return "required" if choice == "any" else choice


def _write_output(output: OutputFormat | None) -> dict[str, Any] | None:
    if output is None:
        return None
    if output.schema is None:
        return {"type": "json_object"}
    shape: dict[str, Any] = {"name": output.name, "schema": output.schema}
    if output.strict is not None:
        shape["strict"] = output.strict
    return {"type": "json_schema", "json_schema": shape}


# ------------------------------------------------------------------ streams


def _finish(reason: Any, called: bool) -> Finish:
    # Some services say "stop" although they call a tool.
    return "tools" if called else _FINISH.get(text(reason), "end")


@dataclass
class _Call:
    id: str
    name: str
    pieces: list[str] = field(default_factory=list)
    extra: list[ThinkingPiece] = field(default_factory=list)
    """What the service hung on it; it is passed on before the call."""


class ChatReader:
    """The first tool call is passed on as it comes. Further ones wait for the end, because a service
    may send their pieces in turns, which the other protocols cannot express."""

    def __init__(self) -> None:
        self._started = False
        self._over = False
        self._reason: Any = None
        self._usage: dict[str, Any] | None = None
        self._calls: list[_Call] = []
        self._places: dict[Any, int] = {}

    def feed(self, event: ServerEvent) -> Iterator[Event]:
        if event.data.strip() == "[DONE]":
            self._over = True
            return
        data = event.json()
        if data is None:
            return
        if error := data.get("error"):
            raise StreamBroken(error if isinstance(error, dict) else {"message": text(error)})
        self._usage = mapping(data.get("usage")) or self._usage
        choice = next(iter(items(data.get("choices"))), None)
        if choice is None:
            return
        if not self._started:
            self._started = True
            yield Started(text(data.get("id")), text(data.get("model")))
        self._usage = mapping(choice.get("usage")) or self._usage
        delta = mapping(choice.get("delta"))
        if thought := text(delta.get("reasoning_content")) or text(delta.get("reasoning")):
            yield ThinkingPiece(thought)
        if said := _plain(delta.get("content")) or text(delta.get("refusal")):
            yield TextPiece(said)
        for call in items(delta.get("tool_calls")):
            yield from self._call(call)
        if choice.get("finish_reason"):
            self._reason = choice["finish_reason"]
            self._over = True

    def _call(self, data: dict[str, Any]) -> Iterator[Event]:
        function = mapping(data.get("function"))
        id, name = text(data.get("id")), text(function.get("name"))
        index = number(data.get("index"))
        place = self._places.get(index if index is not None else id)
        known = self._calls[place] if place is not None else None
        # Some services number every call 0 and tell them apart by their id.
        if place is None or known is None or (id and name and known.id != id):
            place = len(self._calls)
            known = _Call(id or new_id("call"), name)
            known.extra = list(_extra_of(known.id, data))
            self._calls.append(known)
            self._places[index if index is not None else id] = place
            if place == 0:
                yield from known.extra
                yield CallStarted(0, known.id, known.name)
        piece = _arguments(function.get("arguments"))
        if piece and place == 0:
            yield CallPiece(0, piece)
        elif piece:
            known.pieces.append(piece)

    def finish(self) -> Iterator[Event]:
        if not self._started or not self._over:
            raise StreamBroken({"message": "the stream ended before the answer was complete"})
        for place, call in enumerate(self._calls[1:], start=1):
            yield from call.extra
            yield CallStarted(place, call.id, call.name)
            yield CallPiece(place, "".join(call.pieces))
        yield Finished(_finish(self._reason, bool(self._calls)), self._usage)


class ChatWriter:
    def __init__(self, request: Request) -> None:
        self._request = request
        self._head: dict[str, Any] = {}

    def write(self, event_: Event, /) -> bytes:
        match event_:
            case Started(id, model):
                self._head = {
                    "id": id or new_id("chatcmpl"),
                    "object": "chat.completion.chunk",
                    "created": int(time.time()),
                    "model": model or self._request.model,
                }
                return self._chunk({"role": "assistant", "content": ""})
            case TextPiece(said):
                return self._chunk({"content": said})
            case ThinkingPiece(thought):
                return self._chunk({"reasoning_content": thought}) if thought else b""
            case CallStarted(index, id, name):
                function = {"name": name, "arguments": ""}
                call = {"index": index, "id": id, "type": "function", "function": function}
                return self._chunk({"tool_calls": [call]})
            case CallPiece(index, piece):
                return self._chunk({"tool_calls": [{"index": index, "function": {"arguments": piece}}]})
            case Finished(reason):
                out = self._chunk({}, _FINISH_OUT[reason])
                usage = _write_usage(event_)
                if usage and self._request.wants_usage:
                    out += event({**self._head, "choices": [], "usage": usage})
                return out + b"data: [DONE]\n\n"

    def fail(self, message: str, code: str) -> bytes:
        return event({"error": {"message": message, "type": "server_error", "param": None, "code": code}})

    def _chunk(self, delta: dict[str, Any], finish: str | None = None) -> bytes:
        return event({**self._head, "choices": [{"index": 0, "delta": delta, "finish_reason": finish}]})


def _write_usage(finish: Finished) -> dict[str, Any] | None:
    count = finish.tokens
    if count is None:
        return None
    asked = count.input + count.cache_read + count.cache_write
    usage: dict[str, Any] = {
        "prompt_tokens": asked,
        "completion_tokens": count.output,
        "total_tokens": count.total,
        "prompt_tokens_details": {"cached_tokens": count.cache_read},
    }
    if count.reasoning is not None:
        usage["completion_tokens_details"] = {"reasoning_tokens": count.reasoning}
    return usage
