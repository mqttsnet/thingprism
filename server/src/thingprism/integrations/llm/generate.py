"""Google's ``generateContent``, which programs made for Gemini speak.

Three things are different from the other protocols. The model and the wish for a stream stand in the
address and not in the request: inside the gateway they are in the request like everywhere else
(``addressed`` takes them out again). Field names may be written in two ways (``inlineData``,
``inline_data``). And there is no place for reasoning that has to come back with the history except a
seal on the part that follows it (``thoughtSignature``), which every client returns.

Read in its reference (January 2027): ai.google.dev, "Generating content", "Thought signatures",
"Function calling", "API errors".
"""

import base64
import hashlib
import json
import mimetypes
import re
from collections.abc import Iterable, Iterator, Mapping
from typing import Any
from urllib.parse import quote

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
    items,
    mapping,
    new_id,
    number,
    text,
    tool_name,
)
from .sse import ServerEvent, dumps, event

MODELS = "/v1beta/models"
FOLDER = "models/"
"""Stands before the name of a model in its lists."""
MOST_STOPS = 5

_UNFIT = frozenset(
    {"MALFORMED_FUNCTION_CALL", "MALFORMED_RESPONSE", "UNEXPECTED_TOOL_CALL", "TOO_MANY_TOOL_CALLS",
     "MISSING_THOUGHT_SIGNATURE"}
)  # fmt: skip
"""It ended without an answer that could be used. Told as an error, a client tries again; told as an end,
it would stop in the middle of its work without a word."""
_FINISH: dict[str, Finish] = {
    "": "end",
    "STOP": "end",
    "FINISH_REASON_UNSPECIFIED": "end",
    "OTHER": "end",
    "MAX_TOKENS": "length",
    "CONTINUATION": "length",
}
"""Everything else is a refusal: each kind of content that is not written has a word of its own."""
_FINISH_OUT: dict[Finish, str] = {
    "end": "STOP",
    "tools": "STOP",
    "length": "MAX_TOKENS",
    "stop_sequence": "STOP",
    "refusal": "SAFETY",
}
_STATUS = {
    400: "INVALID_ARGUMENT",
    401: "UNAUTHENTICATED",
    403: "PERMISSION_DENIED",
    404: "NOT_FOUND",
    429: "RESOURCE_EXHAUSTED",
    501: "UNIMPLEMENTED",
    502: "UNAVAILABLE",
    503: "UNAVAILABLE",
    504: "DEADLINE_EXCEEDED",
}
_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
"""What every service takes as the id of a call."""


class GenerateCodec:
    protocol: Protocol = "generate"

    def addressed(self, body: dict[str, Any]) -> tuple[str, dict[str, Any]]:
        streamed = body.get("stream") is True
        method = "streamGenerateContent?alt=sse" if streamed else "generateContent"
        rest = {name: value for name, value in body.items() if name not in ("model", "stream")}
        return place(text(body.get("model")), method), rest

    # -------------------------------------------------------------- requests

    def read_request(self, body: dict[str, Any]) -> Request:
        if given(body, "cachedContent") or given(body, "continuationToken"):
            raise RequestError(
                "cachedContent and continuationToken are not supported here: send the whole conversation",
                param="cachedContent",
            )
        contents = items(body.get("contents"))
        if not contents:
            raise RequestError("contents must not be empty", param="contents")
        config = mapping(given(body, "generationConfig"))
        tools, dropped = _tools(body.get("tools"))
        choice, tools = _choice(mapping(given(body, "toolConfig")), tools)
        thinking = mapping(given(config, "thinkingConfig"))
        output, unknown = _output(config)
        dropped += [name for name in unknown if name]
        if (number(given(config, "candidateCount")) or 1) > 1:
            dropped.append("candidateCount")
        if any(kind not in ("TEXT", "text") for kind in _listed(config, "responseModalities")):
            dropped.append("responseModalities")
        return Request(
            model=text(body.get("model")),
            messages=tuple(_messages(contents, tools)),
            system=_words(given(body, "systemInstruction")),
            tools=tuple(tools),
            tool_choice=choice,
            max_tokens=number(given(config, "maxOutputTokens")),
            temperature=decimal(config.get("temperature")),
            top_p=decimal(given(config, "topP")),
            stop=tuple(s for s in _listed(config, "stopSequences") if isinstance(s, str)),
            effort=_effort(thinking),
            output=output,
            stream=body.get("stream") is True,
            wants_thoughts=flag(given(thinking, "includeThoughts")) is True,
            dropped=tuple(dropped),
        )

    def write_request(self, request: Request, *, reasons_back: bool = False) -> dict[str, Any]:
        del reasons_back
        contents = list(_write_contents(paired(_spoken(request.messages))))
        if not contents or contents[0]["role"] != "user":
            contents.insert(0, {"role": "user", "parts": [{"text": "."}]})
        body: dict[str, Any] = {"model": request.model, "contents": contents}
        if request.system:
            body["systemInstruction"] = {"parts": [{"text": request.system}]}
        if request.tools:
            body["tools"] = [{"functionDeclarations": [_write_tool(tool) for tool in request.tools]}]
            if request.tool_choice is not None:
                body["toolConfig"] = {"functionCallingConfig": _write_choice(request.tool_choice)}
        config: dict[str, Any] = {
            "maxOutputTokens": request.max_tokens,
            "temperature": request.temperature,
            "topP": request.top_p,
            "stopSequences": list(request.stop[:MOST_STOPS]) or None,
        }
        if request.output is not None:
            config["responseMimeType"] = "application/json"
            config["responseJsonSchema"] = request.output.schema
        if request.effort is not None:
            config["thinkingConfig"] = {
                "thinkingLevel": request.effort.upper(),
                "includeThoughts": request.effort != "none",
            }
        if config := {name: value for name, value in config.items() if value is not None}:
            body["generationConfig"] = config
        return body | ({"stream": True} if request.stream else {})

    def clean(self, body: dict[str, Any], *, reasons_back: bool = False) -> dict[str, Any]:
        del reasons_back

        def ours(part: Any) -> bool:
            return text(given(mapping(part), "thoughtSignature")).startswith(_MARK)

        def without(part: Any) -> Any:
            if not ours(part):
                return part
            return {k: v for k, v in part.items() if k not in ("thoughtSignature", "thought_signature")}

        contents = body.get("contents")
        if not any(ours(part) for content in items(contents) for part in items(content.get("parts"))):
            return body
        cleaned = [
            content | {"parts": [without(part) for part in content["parts"]]}
            if isinstance(content, dict) and isinstance(content.get("parts"), list)
            else content
            for content in body["contents"]
        ]
        return body | {"contents": cleaned}

    def only_counts(self, event: ServerEvent) -> bool:
        return False  # counts belong to every stream of this protocol

    # -------------------------------------------------------------- answers

    def reader(self) -> "GenerateReader":
        return GenerateReader()

    def read_reply(self, body: dict[str, Any]) -> Iterator[Event]:
        reader = GenerateReader()
        yield from reader.take(body)
        yield from reader.finish()

    def usage_of(self, body: dict[str, Any]) -> dict[str, Any] | None:
        return mapping(body.get("usageMetadata")) or None

    def writer(self, request: Request) -> "GenerateWriter":
        return GenerateWriter(request)

    def write_reply(self, reply: Reply, request: Request) -> dict[str, Any]:
        parts: list[dict[str, Any]] = []
        kept: list[Thinking] = []
        for part in reply.parts:
            match part:
                case Text(said):
                    parts.append({"text": said})
                case Thinking(thought):
                    kept.append(part)
                    if thought and request.wants_thoughts:
                        parts.append({"text": thought, "thought": True})
                case ToolCall(id, name, raw):
                    parts.append(_write_call(id, name, raw, request) | _hang(kept))
                    kept = []
        return _frame(reply.id or new_id("resp"), reply.model or request.model) | _end(
            parts, kept, reply.finish
        )

    def write_error(self, status: int, message: str, code: str) -> dict[str, Any]:
        said = _STATUS.get(status, "INTERNAL" if status >= 500 else "FAILED_PRECONDITION")
        info = {"@type": "type.googleapis.com/google.rpc.ErrorInfo", "reason": code.upper()}
        return {
            "error": {
                "code": status,
                "message": message,
                "status": said,
                "details": [info | {"domain": "thingprism"}],
            }
        }


def bare(model: str) -> str:
    return model.removeprefix(FOLDER)


def place(model: str, method: str) -> str:
    """The name becomes part of an address, and an application may have made it up."""
    name = bare(model)
    if not name or any(step in ("", ".", "..") for step in name.split("/")):
        raise RequestError(f"no such model: {name[:100]}", param="model")
    return f"{MODELS}/{quote(name, safe='/:@')}:{method}"


_HUMP = re.compile(r"(?<=[a-z])(?=[A-Z])")


def given(data: Mapping[str, Any], name: str) -> Any:
    """A field in either spelling."""
    return data[name] if name in data else data.get(_HUMP.sub("_", name).lower())


def _listed(data: Mapping[str, Any], name: str) -> list[Any]:
    value = given(data, name)
    return value if isinstance(value, list) else []


# ------------------------------------------------------------------ reasoning that has to come back

_OURS = b"tp-seal::"
_MARK = base64.b64encode(_OURS).decode()
"""Nine bytes, so that whatever follows begins with this. The field holds base64, and some clients decode
it on the way."""


def _hang(kept: Iterable[Thinking]) -> dict[str, str]:
    """What the next part carries for the reasoning before it. A seal of this protocol stays as it is; any
    other goes with its text, which its maker wants to see again unchanged."""
    kept = [one for one in kept if one.text or one.signature or one.hidden]
    own = [one.signature for one in kept if one.origin == "generate" and one.signature]
    if own or all(one.origin == "generate" for one in kept):
        return {"thoughtSignature": own[0]} if own else {}
    raw = dumps([[one.text, one.signature, one.hidden, one.origin] for one in kept])
    return {"thoughtSignature": base64.b64encode(_OURS + raw.encode()).decode()}


def _hung(signature: str) -> list[Thinking]:
    if not signature.startswith(_MARK):
        return [Thinking(signature=signature, origin="generate")] if signature else []
    plain = signature.replace("-", "+").replace("_", "/")
    try:
        raw = base64.b64decode(plain + "=" * (-len(plain) % 4))
        return [Thinking(*(text(value) for value in one)) for one in json.loads(raw.removeprefix(_OURS))]
    except (ValueError, TypeError):
        return []


# ------------------------------------------------------------------ reading requests


def _words(content: Any) -> str:
    if isinstance(content, str):
        return content
    return "\n\n".join(
        said for part in items(mapping(content).get("parts")) if (said := text(part.get("text")))
    )


def _messages(contents: list[dict[str, Any]], tools: list[Tool]) -> Iterator[Message]:
    wire = {tool.original: tool.name for tool in tools}
    waiting: list[ToolCall] = []
    count = 0
    for content in contents:
        role = text(content.get("role")) or "user"
        if role not in ("user", "model", "function"):
            raise RequestError(f"unknown role: {role}", param="contents")
        said: list[Part] = []
        for part in items(content.get("parts")):
            kept = _hung(text(given(part, "thoughtSignature")))
            own = bool(kept) and kept[0].origin == "generate"  # stays with the part that follows
            # Others want their reasoning first, also when it came back only with the first call.
            place = len(said) if own or any(isinstance(p, ToolCall) for p in said) else 0
            said[place:place] = kept
            if part.get("thought") is True:
                continue  # for people to read; what has to come back hangs on another part
            if call := mapping(given(part, "functionCall")):
                count += 1
                name = text(call.get("name"))
                id = _call_id(text(call.get("id"))) or f"call_{count}"
                waiting.append(
                    ToolCall(id, wire.get(name) or tool_name(name, ()), dumps(mapping(call.get("args"))))
                )
                said.append(waiting[-1])
            elif result := mapping(given(part, "functionResponse")):
                id = _call_id(text(result.get("id"))) or _asked_by(text(result.get("name")), waiting, wire)
                waiting = [call for call in waiting if call.id != id]
                said.append(_result(id, result))
            else:
                said += _part(part)
        yield Message("assistant" if role == "model" else "user", tuple(said))


def _call_id(id: str) -> str:
    """Some clients make ids longer than others take, and send no other name for the call."""
    return id if not id or _ID.fullmatch(id) else f"call_{hashlib.sha256(id.encode()).hexdigest()[:32]}"


def _asked_by(name: str, waiting: list[ToolCall], wire: Mapping[str, str]) -> str:
    """Without an id a result belongs to the first call of that name that has none."""
    known = wire.get(name) or tool_name(name, ())
    return next((call.id for call in waiting if call.name == known), "")


def _result(id: str, result: dict[str, Any]) -> ToolResult:
    response = mapping(result.get("response"))
    failed = set(response) == {"error"}
    only = next(iter(response.values())) if len(response) == 1 and {*response} & _PLAIN_KEYS else response
    said = only if isinstance(only, str) else dumps(only)
    pictures = [
        found for part in items(result.get("parts")) for found in _part(part) if isinstance(found, Image)
    ]
    return ToolResult(id, (Text(said), *pictures), failed)


_PLAIN_KEYS = frozenset({"output", "result", "content", "error"})
"""Names under which clients put the whole result."""


def _part(part: dict[str, Any]) -> Iterator[Part]:
    if said := text(part.get("text")):
        yield Text(said)
    elif data := mapping(given(part, "inlineData")):
        kind, held = text(given(data, "mimeType")), text(data.get("data"))
        name = text(given(data, "displayName"))
        if kind.startswith("image/"):
            yield Image(kind, held)
        elif kind.startswith("text/"):
            yield Text(f"{name}\n\n{_decoded(held)}".strip())
        elif kind == "application/pdf":
            yield Document(kind, held, name=name)
        else:
            raise RequestError(f"content of type {kind or '?'} is not supported here", param="contents")
    elif data := mapping(given(part, "fileData")):
        kind, address = text(given(data, "mimeType")), text(given(data, "fileUri"))
        if not address:
            raise RequestError("fileData needs a fileUri", param="contents")
        if (kind or _guess(address)).startswith("image/"):
            yield Image(url=address)
        else:
            yield Document(kind, url=address, name=text(given(data, "displayName")))
    # The rest are traces of tools that ran at the service; the text around them says what they found.


def _decoded(data: str) -> str:
    try:
        return base64.b64decode(data).decode("utf-8", "replace")
    except ValueError:
        raise RequestError("inlineData must be base64", param="contents") from None


def _guess(address: str) -> str:
    return mimetypes.guess_type(address.partition("?")[0])[0] or ""


def _tools(value: Any) -> tuple[list[Tool], list[str]]:
    """The tools the client runs, and the names of those that only run at the service."""
    tools: list[Tool] = []
    dropped: list[str] = []
    for tool in items(value):
        for function in items(given(tool, "functionDeclarations")):
            name = text(function.get("name"))
            schema = given(function, "parametersJsonSchema")
            tools.append(
                Tool(
                    name=tool_name(name, (t.name for t in tools)),
                    description=text(function.get("description")),
                    schema=mapping(schema) or _json_schema(mapping(function.get("parameters"))),
                    original=name,
                )
            )
        dropped += [name for name in tool if name not in ("functionDeclarations", "function_declarations")]
    return tools, dropped


def _choice(config: dict[str, Any], tools: list[Tool]) -> tuple[ToolChoice | None, list[Tool]]:
    """What the client wants called, and the tools that are left when it allows only some."""
    calling = mapping(given(config, "functionCallingConfig"))
    mode = text(calling.get("mode")).upper()
    allowed = given(calling, "allowedFunctionNames")
    if mode in ("ANY", "VALIDATED") and isinstance(allowed, list) and allowed:
        tools = [tool for tool in tools if tool.original in allowed]
    if mode == "ANY" and tools:
        return (tools[0] if len(tools) == 1 and allowed else "any"), tools
    return ({"AUTO": "auto", "VALIDATED": "auto", "NONE": "none"}.get(mode)), tools  # type: ignore[return-value]


_KEEP_AS_IT_IS = frozenset({"enum", "required", "default"})
_NUMBERS = frozenset({"minItems", "maxItems", "minLength", "maxLength", "minProperties", "maxProperties"})


def _json_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Google's own form of a schema (types in capitals, ``nullable``, numbers as text) in the words of
    JSON Schema."""
    out: dict[str, Any] = {}
    for key, value in schema.items():
        name = re.sub(r"_([a-z])", lambda found: found[1].upper(), key)
        if name in ("nullable", "propertyOrdering", "example") or value is None:
            continue
        if name == "type":
            if (kind := text(value).lower()) != "type_unspecified":
                out[name] = kind or value
        elif name == "format" and value == "enum":
            continue
        elif name == "properties":
            out[name] = {field: _json_schema(mapping(held)) for field, held in mapping(value).items()}
        elif name in _NUMBERS and isinstance(value, str) and value.isdigit():
            out[name] = int(value)
        elif isinstance(value, dict) and name not in _KEEP_AS_IT_IS:
            out[name] = _json_schema(value)
        elif name == "anyOf":
            out[name] = [_json_schema(one) for one in items(value)]
        else:
            out[name] = value
    if schema.get("nullable") is True and isinstance(out.get("type"), str):
        out["type"] = [out["type"], "null"]
        if isinstance(out.get("enum"), list):
            out["enum"] = [*out["enum"], None]
    return out


def _effort(thinking: dict[str, Any]) -> Any:
    if level := effort(text(given(thinking, "thinkingLevel")).lower()):
        return level
    budget = number(given(thinking, "thinkingBudget"))
    if budget is None:
        return None
    if budget <= 0:
        return "none" if budget == 0 else "medium"  # -1: as much as the question needs
    return "low" if budget <= 2048 else "medium" if budget <= 10_000 else "high"


def _output(config: dict[str, Any]) -> tuple[OutputFormat | None, list[str]]:
    """The form of the answer, and what of it cannot be asked for elsewhere."""
    form = mapping(mapping(given(config, "responseFormat")).get("text"))
    kind = text(given(config, "responseMimeType")) or text(given(form, "mimeType"))
    schema = mapping(given(config, "responseJsonSchema")) or mapping(config.get("_responseJsonSchema"))
    schema = schema or mapping(form.get("schema"))
    schema = schema or _json_schema(mapping(given(config, "responseSchema")))
    if kind.lower() in ("application/json", "application_json"):
        return OutputFormat(schema or None), []
    return None, [] if kind.lower() in ("", "text/plain", "text_plain") else ["responseMimeType"]


# ------------------------------------------------------------------ writing requests


def _spoken(messages: Iterable[Message]) -> Iterator[Message]:
    """There are only two speakers, so instructions in the middle become text of the user."""
    for message in messages:
        if message.role != "system":
            yield message
        elif said := "\n\n".join(part.text for part in message.parts if isinstance(part, Text)):
            yield Message("user", (Text(f"<system>\n{said}\n</system>"),))


def _write_contents(messages: Iterable[Message]) -> Iterator[dict[str, Any]]:
    names: dict[str, str] = {}
    for message in messages:
        parts: list[dict[str, Any]] = []
        seal = ""
        for part in message.parts:
            if isinstance(part, Thinking):
                seal = part.signature if part.origin == "generate" and part.signature else seal
                continue
            if isinstance(part, ToolCall):
                names[part.id] = part.name
            if (written := _write_part(part, names)) is None:
                continue
            if seal and message.role == "assistant":
                written, seal = written | {"thoughtSignature": seal}, ""
            parts.append(written)
        if seal:
            parts.append({"text": "", "thoughtSignature": seal})
        if parts:
            yield {"role": "model" if message.role == "assistant" else "user", "parts": parts}


def _write_part(part: Part, names: Mapping[str, str]) -> dict[str, Any] | None:
    match part:
        case Text(said):
            return {"text": said} if said else None
        case Image() | Document():
            return _write_media(part)
        case ToolCall(id, name, raw):
            return {"functionCall": {"id": id, "name": name, "args": arguments(raw)}}
        case ToolResult(call_id, parts, is_error):
            said = "\n\n".join(p.text for p in parts if isinstance(p, Text))
            result: dict[str, Any] = {
                "id": call_id,
                "name": names.get(call_id, "tool"),
                "response": {"error" if is_error else "output": said},
            }
            if pictures := [_write_media(p) for p in parts if isinstance(p, Image)]:
                result["parts"] = pictures
            return {"functionResponse": result}
    return None


def _write_media(part: Image | Document) -> dict[str, Any]:
    if not part.url:
        return {"inlineData": {"mimeType": part.media_type, "data": part.data}}
    kind = part.media_type or _guess(part.url)
    return {"fileData": {"fileUri": part.url} | ({"mimeType": kind} if kind else {})}


_EMPTY = frozenset({"type", "properties", "required", "additionalProperties", "$schema"})


def _write_tool(tool: Tool) -> dict[str, Any]:
    schema = FREE_FORM if tool.free_form else tool.schema
    out: dict[str, Any] = {"name": tool.name, "description": tool.description}
    # A tool that takes nothing says nothing about it: an object without fields is refused by some.
    nothing = not schema.get("properties") and schema.keys() <= _EMPTY
    return out if nothing else out | {"parametersJsonSchema": schema}


def _write_choice(choice: ToolChoice) -> dict[str, Any]:
    if isinstance(choice, Tool):
        return {"mode": "ANY", "allowedFunctionNames": [choice.name]}
    return {"mode": {"auto": "AUTO", "none": "NONE", "any": "ANY"}[choice]}


# ------------------------------------------------------------------ streams


class GenerateReader:
    """Every event is an answer of its own that holds the next parts; calls come whole."""

    def __init__(self) -> None:
        self._started = False
        self._reason = ""
        self._usage: dict[str, Any] | None = None
        self._calls = 0
        self._said = False

    def feed(self, event: ServerEvent) -> Iterator[Event]:
        if (data := event.json()) is not None:
            yield from self.take(data)

    def take(self, data: dict[str, Any]) -> Iterator[Event]:
        if error := data.get("error"):
            raise StreamBroken(error if isinstance(error, dict) else {"message": text(error)})
        self._usage = mapping(data.get("usageMetadata")) or self._usage
        feedback, candidate = (
            mapping(data.get("promptFeedback")),
            next(iter(items(data.get("candidates"))), None),
        )
        if candidate is None and not feedback.get("blockReason"):
            return
        if not self._started:
            self._started = True
            yield Started(text(data.get("responseId")), text(data.get("modelVersion")))
        if candidate is None:
            self._reason = text(feedback["blockReason"])
            return
        for part in items(mapping(candidate.get("content")).get("parts")):
            yield from self._part(part)
        if reason := text(candidate.get("finishReason")):
            self._reason = reason

    def _part(self, part: dict[str, Any]) -> Iterator[Event]:
        said, seal = text(part.get("text")), text(part.get("thoughtSignature"))
        if said and part.get("thought") is True:
            yield ThinkingPiece(said, seal, origin="generate")
            return
        if seal:
            yield ThinkingPiece(signature=seal, origin="generate")
        if said:
            self._said = True
            yield TextPiece(said)
        if call := mapping(part.get("functionCall")):
            yield CallStarted(self._calls, text(call.get("id")) or new_id("call"), text(call.get("name")))
            yield CallPiece(self._calls, dumps(mapping(call.get("args"))))
            self._calls += 1

    def finish(self) -> Iterator[Event]:
        if not self._started or not self._reason:
            raise StreamBroken({"message": "the stream ended before the answer was complete"})
        if self._reason in _UNFIT and not self._said and not self._calls:
            raise StreamBroken({"status": self._reason})  # its words may quote the conversation
        reason = _FINISH.get(self._reason, "end" if self._reason in _UNFIT else "refusal")
        yield Finished("tools" if self._calls and reason == "end" else reason, self._usage)


class GenerateWriter:
    """A call is only sent when it is whole. All of them come at the end: a service may send their pieces
    in turns."""

    def __init__(self, request: Request) -> None:
        self._request = request
        self._head: dict[str, Any] = {}
        self._kept: list[Thinking] = []
        self._calls: dict[int, tuple[CallStarted, dict[str, str], list[str]]] = {}

    def write(self, event_: Event, /) -> bytes:
        match event_:
            case Started(id, model):
                self._head = _frame(id or new_id("resp"), model or self._request.model)
            case TextPiece(said) if said:
                return self._chunk({"text": said})
            case ThinkingPiece(thought, signature, hidden, origin):
                self._keep(Thinking(thought, signature, hidden, origin))
                if thought and self._request.wants_thoughts:
                    return self._chunk({"text": thought, "thought": True})
            case CallStarted(index):
                self._calls[index] = (event_, _hang(self._kept), [])
                self._kept = []
            case CallPiece(index, piece):
                self._calls[index][2].append(piece)
            case Finished():
                parts = [
                    _write_call(call.id, call.name, "".join(pieces), self._request) | seal
                    for call, seal, pieces in self._calls.values()
                ]
                return event(self._head | _end(parts, self._kept, event_))
        return b""

    def fail(self, message: str, code: str) -> bytes:
        return event(GenerateCodec().write_error(503, message, code))

    def _keep(self, piece: Thinking) -> None:
        """Pieces of one block of reasoning, which its seal ends."""
        last = self._kept[-1] if self._kept else None
        if last is None or last.signature or last.hidden or piece.hidden:
            self._kept.append(piece)
        else:
            self._kept[-1] = Thinking(
                last.text + piece.text, piece.signature, "", piece.origin or last.origin
            )

    def _chunk(self, part: dict[str, Any]) -> bytes:
        content = {"role": "model", "parts": [part]}
        return event(self._head | {"candidates": [{"content": content, "index": 0}]})


# ------------------------------------------------------------------ writing answers


def _frame(id: str, model: str) -> dict[str, Any]:
    return {"responseId": id, "modelVersion": model}


def _write_call(id: str, name: str, raw: str, request: Request) -> dict[str, Any]:
    known = request.tool(name)
    called = known.original if known is not None and known.original else name
    return {"functionCall": {"id": id, "name": called, "args": arguments(raw)}}


def _end(parts: list[dict[str, Any]], kept: list[Thinking], finish: Finished) -> dict[str, Any]:
    """The last piece, or the whole answer. Reasoning that nothing followed hangs on an empty text."""
    if (seal := _hang(kept)) or not parts:
        parts = [*parts, {"text": ""} | seal]
    out: dict[str, Any] = {
        "candidates": [
            {
                "content": {"role": "model", "parts": parts},
                "finishReason": _FINISH_OUT[finish.reason],
                "index": 0,
            }
        ]
    }
    count = finish.tokens
    if count is None:
        return out
    thought = count.reasoning or 0
    usage = {
        "promptTokenCount": count.input + count.cache_read + count.cache_write,
        "candidatesTokenCount": count.output - thought,
        "totalTokenCount": count.total,
    }
    if count.cache_read:
        usage["cachedContentTokenCount"] = count.cache_read
    if count.reasoning is not None:
        usage["thoughtsTokenCount"] = thought
    return out | {"usageMetadata": usage}
