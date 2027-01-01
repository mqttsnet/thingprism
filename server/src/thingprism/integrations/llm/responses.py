"""OpenAI Responses, the protocol Codex speaks.

Nothing is stored between requests: a client sends the whole conversation each time, as Codex does.
Reasoning goes back and forth in ``encrypted_content``.
"""

import json
import time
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
    collect,
    paired,
)
from .errors import RequestError
from .shapes import (
    Protocol,
    arguments,
    decimal,
    document,
    effort,
    flag,
    image,
    image_address,
    is_sealed,
    items,
    mapping,
    new_id,
    number,
    seal,
    text,
    tool_name,
    unseal,
)
from .sse import ServerEvent, dumps, event

_HIDDEN = "hidden:"
"""Marks reasoning that another protocol sent encrypted, to tell it from a signature."""
_INCOMPLETE: dict[Finish, str] = {"length": "max_output_tokens", "refusal": "content_filter"}


class ResponsesCodec:
    protocol: Protocol = "responses"

    def addressed(self, body: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        return "/responses", body

    # -------------------------------------------------------------- requests

    def read_request(self, body: dict[str, Any]) -> Request:
        if body.get("previous_response_id"):
            raise RequestError(
                "previous_response_id is not supported here: send the whole conversation in input",
                param="previous_response_id",
            )
        tools, dropped = _tools(body.get("tools"))
        system = [text(body.get("instructions"))]
        messages: list[Message] = []
        given = body.get("input")
        if isinstance(given, str) and given:
            messages.append(Message("user", (Text(given),)))
        for item in items(given):
            message = _item(item, tools)
            if message is None:
                continue
            if message.role == "system" and not messages:
                system += [part.text for part in message.parts if isinstance(part, Text)]
            else:
                messages.append(message)
        if not messages:
            raise RequestError("input must not be empty", param="input")
        return Request(
            model=text(body.get("model")),
            messages=tuple(messages),
            system="\n\n".join(part for part in system if part),
            tools=tuple(tools),
            tool_choice=_choice(body.get("tool_choice"), tools),
            parallel_tools=flag(body.get("parallel_tool_calls")),
            max_tokens=number(body.get("max_output_tokens")),
            temperature=decimal(body.get("temperature")),
            top_p=decimal(body.get("top_p")),
            effort=effort(mapping(body.get("reasoning")).get("effort")),
            output=_output(mapping(mapping(body.get("text")).get("format"))),
            stream=body.get("stream") is True,
            dropped=tuple(dropped),
        )

    def write_request(self, request: Request, *, reasons_back: bool = False) -> dict[str, Any]:
        del reasons_back
        given: list[dict[str, Any]] = []
        for message in paired(request.messages):
            given += _write_message(message)
        body: dict[str, Any] = {
            "model": request.model,
            "input": given,
            "store": False,
            "include": ["reasoning.encrypted_content"],
        }
        if request.tools:
            body["tools"] = [_write_tool(tool) for tool in request.tools]
            if request.tool_choice is not None:
                body["tool_choice"] = _write_choice(request.tool_choice)
            if request.parallel_tools is not None:
                body["parallel_tool_calls"] = request.parallel_tools
        optional = {
            "instructions": request.system or None,
            "max_output_tokens": request.max_tokens,
            "temperature": request.temperature,
            "top_p": request.top_p,
            "reasoning": {"effort": request.effort, "summary": "auto"} if request.effort else None,
            "text": _write_output(request.output),
            "stream": request.stream or None,
        }
        return body | {name: value for name, value in optional.items() if value is not None}

    def clean(self, body: dict[str, Any], *, reasons_back: bool = False) -> dict[str, Any]:
        del reasons_back
        given = body.get("input")
        if not isinstance(given, list):
            return body
        kept = [item for item in given if not is_sealed(text(mapping(item).get("encrypted_content")))]
        return body if len(kept) == len(given) else body | {"input": kept}

    def only_counts(self, event: ServerEvent) -> bool:
        return False  # counts belong to every stream of this protocol

    # -------------------------------------------------------------- answers

    def reader(self) -> "ResponsesReader":
        return ResponsesReader()

    def read_reply(self, body: dict[str, Any]) -> Iterator[Event]:
        if body.get("status") == "failed" or not isinstance(body.get("output"), list):
            raise StreamBroken(mapping(body.get("error")) or body)
        yield Started(text(body.get("id")), text(body.get("model")))
        count = 0
        for item in items(body["output"]):
            for found in _output_item(item, count):
                yield found
                count += isinstance(found, CallStarted)
        yield Finished(_finish(body, called=count > 0), self.usage_of(body))

    def usage_of(self, body: dict[str, Any]) -> dict[str, Any] | None:
        return mapping(body.get("usage")) or mapping(mapping(body.get("response")).get("usage")) or None

    def writer(self, request: Request) -> "ResponsesWriter":
        return ResponsesWriter(request)

    def write_reply(self, reply: Reply, request: Request) -> dict[str, Any]:
        out = _frame(reply.id or new_id("resp"), reply.model or request.model)
        output = [_reply_item(part, request) for part in reply.parts]
        return out | _end(reply.finish) | {"output": output}

    def write_error(self, status: int, message: str, code: str) -> dict[str, Any]:
        kind = {401: "authentication_error", 429: "rate_limit_error"}.get(status)
        kind = kind or ("invalid_request_error" if status < 500 else "server_error")
        return {"error": {"message": message, "type": kind, "param": None, "code": code}}


# ------------------------------------------------------------------ reading requests


def _tools(value: Any) -> tuple[list[Tool], list[str]]:
    """The tools the client runs, and the names of those that only run at OpenAI."""
    tools: list[Tool] = []
    dropped: list[str] = []

    def add(tool: dict[str, Any], namespace: str) -> None:
        name = text(tool.get("name"))
        full = f"{namespace}__{name}" if namespace else name
        tools.append(
            Tool(
                name=tool_name(full, (t.name for t in tools)),
                description=text(tool.get("description")) + _grammar(mapping(tool.get("format"))),
                schema=mapping(tool.get("parameters")),
                strict=flag(tool.get("strict")),
                original=name,
                namespace=namespace,
                free_form=tool.get("type") == "custom",
            )
        )

    for tool in items(value):
        match tool.get("type"):
            case "function" | "custom":
                add(tool, "")
            case "namespace":
                for inner in items(tool.get("tools")):
                    if inner.get("type", "function") in ("function", "custom"):
                        add(inner, text(tool.get("name")))
            case kind:
                dropped.append(text(kind) or "tool")
    return tools, dropped


def _grammar(form: dict[str, Any]) -> str:
    """A free-form tool may prescribe a grammar. Other services cannot enforce it, but the model can
    follow it."""
    definition = text(form.get("definition"))
    return (
        f"\n\nThe input must follow this {text(form.get('syntax'))} grammar:\n{definition}"
        if definition
        else ""
    )


def _wire_name(item: dict[str, Any], tools: list[Tool]) -> str:
    name, namespace = text(item.get("name")), text(item.get("namespace"))
    known = next((t for t in tools if t.original == name and t.namespace == namespace), None)
    return known.name if known else tool_name(f"{namespace}__{name}" if namespace else name, ())


def _item(item: dict[str, Any], tools: list[Tool]) -> Message | None:
    match item.get("type", "message"):
        case "message":
            role = item.get("role")
            if role in ("system", "developer"):
                return Message("system", tuple(_content(item.get("content"))))
            if role not in ("user", "assistant"):
                raise RequestError(f"unknown role: {role}", param="input")
            return Message(role, tuple(_content(item.get("content"))))
        case "function_call":
            call = ToolCall(text(item.get("call_id")), _wire_name(item, tools), text(item.get("arguments")))
            return Message("assistant", (call,))
        case "custom_tool_call":
            raw = dumps({"input": text(item.get("input"))})
            return Message("assistant", (ToolCall(text(item.get("call_id")), _wire_name(item, tools), raw),))
        case "function_call_output" | "custom_tool_call_output":
            inner = tuple(p for p in _content(item.get("output")) if isinstance(p, Text | Image))
            return Message("user", (ToolResult(text(item.get("call_id")), inner or (Text(""),)),))
        case "reasoning":
            thought = "\n\n".join(
                text(part.get("text")) for part in items(item.get("summary")) + items(item.get("content"))
            )
            signature, origin = unseal(text(item.get("encrypted_content")), "responses")
            if signature.startswith(_HIDDEN):
                return Message(
                    "assistant", (Thinking(hidden=signature.removeprefix(_HIDDEN), origin=origin),)
                )
            return Message("assistant", (Thinking(thought, signature, "", origin),))
        case "item_reference":
            raise RequestError("item_reference is not supported here: send the item itself", param="input")
    return None  # traces of tools that ran at OpenAI


def _content(value: Any) -> Iterator[Part]:
    if isinstance(value, str):
        if value:
            yield Text(value)
        return
    for part in items(value):
        match part.get("type"):
            case "input_text" | "output_text" | "text" | "summary_text":
                if said := text(part.get("text")):
                    yield Text(said)
            case "refusal":
                yield Text(text(part.get("refusal")))
            case "input_image":
                if not (address := text(part.get("image_url"))):
                    raise RequestError("images have to be sent with their data or address", param="input")
                yield image(address)
            case "input_file":
                if not (address := text(part.get("file_data")) or text(part.get("file_url"))):
                    raise RequestError("files have to be sent with their data or address", param="input")
                yield document(address, text(part.get("filename")))
            case kind:
                raise RequestError(f"content of type {kind} is not supported here", param="input")


def _choice(value: Any, tools: list[Tool]) -> ToolChoice | None:
    if value in ("auto", "none"):
        return value
    if value == "required":
        return "any"
    name = text(mapping(value).get("name"))
    return next((tool for tool in tools if tool.original == name), None)


def _output(form: dict[str, Any]) -> OutputFormat | None:
    match form.get("type"):
        case "json_object":
            return OutputFormat()
        case "json_schema":
            name = text(form.get("name")) or "answer"
            return OutputFormat(mapping(form.get("schema")), name, flag(form.get("strict")))
    return None


# ------------------------------------------------------------------ writing requests


def _write_message(message: Message) -> Iterator[dict[str, Any]]:
    """Calls, results and reasoning are items of their own; the words between them stay together."""
    words: list[dict[str, Any]] = []
    role = "developer" if message.role == "system" else message.role
    for part in message.parts:
        if isinstance(part, Text):
            kind = "output_text" if role == "assistant" else "input_text"
            words.append({"type": kind, "text": part.text})
            continue
        if isinstance(part, Image):
            words.append({"type": "input_image", "image_url": image_address(part)})
            continue
        if isinstance(part, Document):
            place = (
                {"file_url": part.url}
                if part.url
                else {"file_data": f"data:{part.media_type};base64,{part.data}"}
            )
            words.append({"type": "input_file", "filename": part.name or "document.pdf"} | place)
            continue
        if words:
            yield {"type": "message", "role": role, "content": words}
            words = []
        match part:
            case ToolCall(id, name, raw):
                yield {"type": "function_call", "call_id": id, "name": name, "arguments": raw or "{}"}
            case ToolResult(call_id, parts, is_error):
                yield {
                    "type": "function_call_output",
                    "call_id": call_id,
                    "output": _write_result(parts, is_error),
                }
            case Thinking(thought, signature, _, "responses") if signature:
                summary = [{"type": "summary_text", "text": thought}] if thought else []
                yield {"type": "reasoning", "summary": summary, "encrypted_content": signature}
    if words:
        yield {"type": "message", "role": role, "content": words}


def _write_result(parts: tuple[Text | Image, ...], is_error: bool) -> str | list[dict[str, Any]]:
    said = "\n\n".join(part.text for part in parts if isinstance(part, Text))
    said = f"Error: {said}" if is_error else said
    pictures = [part for part in parts if isinstance(part, Image)]
    if not pictures:
        return said
    out = [{"type": "input_text", "text": said}] if said else []
    return out + [{"type": "input_image", "image_url": image_address(picture)} for picture in pictures]


def _write_tool(tool: Tool) -> dict[str, Any]:
    return {
        "type": "function",
        "name": tool.name,
        "description": tool.description,
        "parameters": FREE_FORM if tool.free_form else tool.schema or {"type": "object", "properties": {}},
        # Left out, it would be on, and most schemas do not meet its rules.
        "strict": bool(tool.strict) and not tool.free_form,
    }


def _write_choice(choice: ToolChoice) -> Any:
    if isinstance(choice, Tool):
        return {"type": "function", "name": choice.name}
    return "required" if choice == "any" else choice


def _write_output(output: OutputFormat | None) -> dict[str, Any] | None:
    if output is None:
        return None
    if output.schema is None:
        return {"format": {"type": "json_object"}}
    form = {"type": "json_schema", "name": output.name, "schema": output.schema}
    return {"format": form | {"strict": bool(output.strict)}}


# ------------------------------------------------------------------ reading answers


def _output_item(item: dict[str, Any], index: int) -> Iterator[Event]:
    match item.get("type"):
        case "message":
            for part in items(item.get("content")):
                if said := text(part.get("text")) or text(part.get("refusal")):
                    yield TextPiece(said)
        case "reasoning":
            thought = "\n\n".join(text(part.get("text")) for part in items(item.get("summary")))
            yield ThinkingPiece(thought, text(item.get("encrypted_content")), origin="responses")
        case "function_call":
            yield CallStarted(index, text(item.get("call_id")), text(item.get("name")))
            yield CallPiece(index, text(item.get("arguments")))


def _finish(response: dict[str, Any], *, called: bool) -> Finish:
    reason = mapping(response.get("incomplete_details")).get("reason")
    if reason == "content_filter":
        return "refusal"
    if response.get("status") == "incomplete" or reason:
        return "length"
    return "tools" if called else "end"


class ResponsesReader:
    def __init__(self) -> None:
        self._calls: dict[int, int] = {}
        self._streamed: set[tuple[int, str]] = set()
        """Items whose text came piece by piece, so that the whole of it is not passed on again."""
        self._last: dict[str, Any] | None = None

    def feed(self, event: ServerEvent) -> Iterator[Event]:
        data = event.json() or {}
        place = number(data.get("output_index")) or 0
        kind = text(data.get("type"))
        match kind:
            case "error":
                raise StreamBroken(mapping(data.get("error")) or data)
            case "response.failed":
                response = mapping(data.get("response"))
                raise StreamBroken(mapping(response.get("error")) or {"message": "the response failed"})
            case "response.created":
                response = mapping(data.get("response"))
                yield Started(text(response.get("id")), text(response.get("model")))
            case "response.output_text.delta" | "response.refusal.delta":
                self._streamed.add((place, "text"))
                yield TextPiece(text(data.get("delta")))
            case "response.reasoning_summary_text.delta" | "response.reasoning_text.delta":
                self._streamed.add((place, "text"))
                yield ThinkingPiece(text(data.get("delta")), origin="responses")
            case "response.reasoning_summary_part.added" if (place, "text") in self._streamed:
                yield ThinkingPiece("\n\n", origin="responses")
            case "response.output_item.added":
                item = mapping(data.get("item"))
                if item.get("type") == "function_call":
                    self._calls[place] = index = len(self._calls)
                    yield CallStarted(index, text(item.get("call_id")), text(item.get("name")))
            case "response.function_call_arguments.delta" if place in self._calls:
                self._streamed.add((place, "text"))
                yield CallPiece(self._calls[place], text(data.get("delta")))
            case "response.output_item.done":
                yield from self._item_done(place, mapping(data.get("item")))
            case "response.completed" | "response.incomplete":
                self._last = mapping(data.get("response"))

    def _item_done(self, place: int, item: dict[str, Any]) -> Iterator[Event]:
        """What the pieces have not said: the seal of reasoning, or everything when none came."""
        streamed = (place, "text") in self._streamed
        for found in _output_item(item, self._calls.get(place, 0)):
            if isinstance(found, ThinkingPiece) and streamed:
                if found.signature:
                    yield ThinkingPiece(signature=found.signature, origin="responses")
            elif isinstance(found, CallStarted) and place not in self._calls:
                self._calls[place] = index = len(self._calls)
                yield CallStarted(index, found.id, found.name)
            elif isinstance(found, CallPiece) and not streamed:
                yield CallPiece(self._calls[place], found.text)
            elif not streamed and not isinstance(found, CallStarted):
                yield found

    def finish(self) -> Iterator[Event]:
        if self._last is None:
            raise StreamBroken({"message": "the stream ended before the answer was complete"})
        usage = mapping(self._last.get("usage")) or None
        yield Finished(_finish(self._last, called=bool(self._calls)), usage)


# ------------------------------------------------------------------ writing answers


def _frame(id: str, model: str) -> dict[str, Any]:
    return {
        "id": id,
        "object": "response",
        "created_at": int(time.time()),
        "status": "in_progress",
        "model": model,
        "output": [],
        "error": None,
        "incomplete_details": None,
        "usage": None,
    }


def _end(finish: Finished) -> dict[str, Any]:
    reason = _INCOMPLETE.get(finish.reason)
    out: dict[str, Any] = {
        "status": "incomplete" if reason else "completed",
        "incomplete_details": {"reason": reason} if reason else None,
        "usage": None,
    }
    if (count := finish.tokens) is not None:
        asked = count.input + count.cache_read + count.cache_write
        out["usage"] = {
            "input_tokens": asked,
            "input_tokens_details": {"cached_tokens": count.cache_read},
            "output_tokens": count.output,
            "output_tokens_details": {"reasoning_tokens": count.reasoning or 0},
            "total_tokens": count.total,
        }
    return out


def _reply_item(part: Text | Thinking | ToolCall, request: Request) -> dict[str, Any]:
    """A finished item, as it stands in the whole answer and in ``output_item.done``."""
    match part:
        case Text(said):
            content = [{"type": "output_text", "text": said, "annotations": []}]
            return {
                "id": new_id("msg"),
                "type": "message",
                "status": "completed",
                "role": "assistant",
                "content": content,
            }
        case Thinking(thought, signature, hidden, origin):
            sealed = seal(f"{_HIDDEN}{hidden}" if hidden else signature, origin, "responses")
            summary = [{"type": "summary_text", "text": thought}] if thought else []
            item: dict[str, Any] = {"id": new_id("rs"), "type": "reasoning", "summary": summary}
            return item | {"encrypted_content": sealed or None}
        case ToolCall(id, name, raw):
            tool = request.tool(name) or Tool(name, original=name)
            item = {"status": "completed", "call_id": id, "name": tool.original}
            if tool.namespace:
                item["namespace"] = tool.namespace
            if tool.free_form:
                return {"id": new_id("ctc"), "type": "custom_tool_call", "input": _free(raw)} | item
            return {"id": new_id("fc"), "type": "function_call", "arguments": raw or "{}"} | item


def _free(raw: str) -> str:
    """The plain text inside a free-form tool's JSON arguments."""
    value = arguments(raw).get("input")
    return value if isinstance(value, str) else json.dumps(value, ensure_ascii=False) if value else ""


class ResponsesWriter:
    """Every part of the answer is an item with its own beginning and end. The items are kept, since
    the last event repeats all of them."""

    def __init__(self, request: Request) -> None:
        self._request = request
        self._frame: dict[str, Any] = {}
        self._number = 0
        self._output: list[dict[str, Any]] = []
        self._events: list[Event] = []  # of the item that is open
        self._item: dict[str, Any] = {}

    def write(self, event_: Event, /) -> bytes:
        match event_:
            case Started(id, model):
                self._frame = _frame(id or new_id("resp"), model or self._request.model)
                return self._send("response.created", response=self._frame) + self._send(
                    "response.in_progress", response=self._frame
                )
            case TextPiece(said):
                out = self._open(event_)
                return out + self._on_item(
                    "response.output_text.delta", content_index=0, delta=said, logprobs=[]
                )
            case ThinkingPiece(thought, signature, hidden):
                out = self._open(event_)
                if thought:
                    out += self._on_item(
                        "response.reasoning_summary_text.delta", summary_index=0, delta=thought
                    )
                return out + self._close() if signature or hidden else out
            case CallStarted():
                return self._open(event_)
            case CallPiece(_, piece):
                self._events.append(event_)
                if self._item.get("type") == "custom_tool_call":
                    return b""  # only complete JSON gives the text back
                return self._on_item("response.function_call_arguments.delta", delta=piece)
            case Finished():
                out = self._close()
                response = self._frame | _end(event_) | {"output": self._output}
                return out + self._send(f"response.{response['status']}", response=response)

    def fail(self, message: str, code: str) -> bytes:
        response = self._frame | {"status": "failed", "error": {"code": code, "message": message}}
        return self._send("response.failed", response=response)

    def _open(self, event_: Event) -> bytes:
        """Goes on with the open item, or closes it and begins the next."""
        first = self._events[0] if self._events else None
        if type(first) is type(event_) and not isinstance(event_, CallStarted):
            self._events.append(event_)
            return b""
        out = self._close()
        self._events = [event_]
        self._item = _reply_item(collect([event_]).parts[0], self._request)
        started = {**self._item, "status": "in_progress"}
        match self._item["type"]:
            case "message":
                started["content"] = []
            case "reasoning":
                started |= {"summary": [], "encrypted_content": None}
            case "function_call":
                started["arguments"] = ""
        out += self._send("response.output_item.added", output_index=len(self._output), item=started)
        if self._item["type"] == "message":
            part = {"type": "output_text", "text": "", "annotations": []}
            out += self._on_item("response.content_part.added", content_index=0, part=part)
        elif self._item["type"] == "reasoning":
            part = {"type": "summary_text", "text": ""}
            out += self._on_item("response.reasoning_summary_part.added", summary_index=0, part=part)
        return out

    def _close(self) -> bytes:
        if not self._events:
            return b""
        done = _reply_item(collect(self._events).parts[0], self._request) | {"id": self._item["id"]}
        out = b""
        match done["type"]:
            case "message":
                part = done["content"][0]
                out += self._on_item(
                    "response.output_text.done", content_index=0, text=part["text"], logprobs=[]
                )
                out += self._on_item("response.content_part.done", content_index=0, part=part)
            case "reasoning":
                part = (done["summary"] or [{"type": "summary_text", "text": ""}])[0]
                out += self._on_item(
                    "response.reasoning_summary_text.done", summary_index=0, text=part["text"]
                )
                out += self._on_item("response.reasoning_summary_part.done", summary_index=0, part=part)
            case "function_call":
                out += self._on_item("response.function_call_arguments.done", arguments=done["arguments"])
            case "custom_tool_call":
                out += self._on_item("response.custom_tool_call_input.delta", delta=done["input"])
                out += self._on_item("response.custom_tool_call_input.done", input=done["input"])
        out += self._send("response.output_item.done", output_index=len(self._output), item=done)
        self._output.append(done)
        self._events, self._item = [], {}
        return out

    def _on_item(self, kind: str, **values: Any) -> bytes:
        return self._send(kind, item_id=self._item["id"], output_index=len(self._output), **values)

    def _send(self, kind: str, **values: Any) -> bytes:
        data = {"type": kind, "sequence_number": self._number, **values}
        self._number += 1
        return event(data, kind)
