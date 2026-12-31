"""A conversation with a model, independent of the protocol it is spoken in.

The gateway takes requests in four protocols and passes them to services that may speak another
one. Instead of translating each pair, every protocol is read into and written from the shapes here
(``chat``, ``responses``, ``messages`` and ``generate`` are the translators).

Only what all of them can express is kept. What a request asks for beyond that, such as a vendor's own
web search, is listed in ``Request.dropped``, so that it shows in the log instead of vanishing.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Any, Literal

from thingprism.core.schemas import TokenCount

# ------------------------------------------------------------------ what a message is made of


@dataclass(frozen=True, slots=True)
class Text:
    text: str


@dataclass(frozen=True, slots=True)
class Image:
    """Either the data (base64) with its type, or an address."""

    media_type: str = ""
    data: str = field(default="", repr=False)
    url: str = ""


@dataclass(frozen=True, slots=True)
class Document:
    media_type: str = ""
    data: str = field(default="", repr=False)
    url: str = ""
    name: str = ""


@dataclass(frozen=True, slots=True)
class Thinking:
    """The model's reasoning. ``signature`` is the seal some services want to see again unchanged;
    it means something only in the protocol it came from (``origin``)."""

    text: str = ""
    signature: str = ""
    hidden: str = field(default="", repr=False)
    """Reasoning that came encrypted, without readable text."""
    origin: str = ""


@dataclass(frozen=True, slots=True)
class ToolCall:
    id: str
    name: str
    arguments: str
    """JSON text, exactly as the model wrote it."""


@dataclass(frozen=True, slots=True)
class ToolResult:
    call_id: str
    parts: tuple["Text | Image", ...]
    is_error: bool = False


Part = Text | Image | Document | Thinking | ToolCall | ToolResult
Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True, slots=True)
class Message:
    role: Role
    parts: tuple[Part, ...]


# ------------------------------------------------------------------ what is asked


@dataclass(frozen=True, slots=True)
class Tool:
    """A tool the client runs. ``name`` is unique in the request and safe for every protocol; how the
    client itself calls it is in ``original`` and ``namespace``."""

    name: str
    description: str = ""
    schema: dict[str, Any] = field(default_factory=dict)
    strict: bool | None = None
    original: str = ""
    namespace: str = ""
    free_form: bool = False
    """The client expects plain text instead of JSON arguments. Services that only know JSON get a
    tool with one string argument, ``input``, and the answer is unpacked again."""


ToolChoice = Literal["auto", "none", "any"] | Tool
Effort = Literal["none", "minimal", "low", "medium", "high", "xhigh", "max"]
EFFORTS: tuple[Effort, ...] = ("none", "minimal", "low", "medium", "high", "xhigh", "max")


@dataclass(frozen=True, slots=True)
class OutputFormat:
    """The answer has to be JSON, of this shape if there is a schema."""

    schema: dict[str, Any] | None = None
    name: str = "answer"
    strict: bool | None = None


@dataclass(frozen=True, slots=True)
class Request:
    model: str
    messages: tuple[Message, ...]
    system: str = ""
    tools: tuple[Tool, ...] = ()
    tool_choice: ToolChoice | None = None
    parallel_tools: bool | None = None
    max_tokens: int | None = None
    temperature: float | None = None
    top_p: float | None = None
    stop: tuple[str, ...] = ()
    effort: Effort | None = None
    """How much to think; ``None``: the client did not say."""
    output: OutputFormat | None = None
    stream: bool = False
    wants_usage: bool = True
    """Chat clients get token counts in a stream only when they ask."""
    wants_thoughts: bool = True
    """Clients of ``generate`` get reasoning to read only when they ask: some take it for the answer."""
    dropped: tuple[str, ...] = ()
    """Features that could not be carried over, by name."""

    def tool(self, name: str) -> Tool | None:
        return next((tool for tool in self.tools if tool.name == name), None)


# ------------------------------------------------------------------ what is answered

Finish = Literal["end", "tools", "length", "stop_sequence", "refusal"]


@dataclass(frozen=True, slots=True)
class Started:
    id: str
    model: str


@dataclass(frozen=True, slots=True)
class TextPiece:
    text: str


@dataclass(frozen=True, slots=True)
class ThinkingPiece:
    text: str = ""
    signature: str = ""
    hidden: str = field(default="", repr=False)
    origin: str = ""


@dataclass(frozen=True, slots=True)
class CallStarted:
    index: int
    """Numbers the calls of one answer from 0."""
    id: str
    name: str


@dataclass(frozen=True, slots=True)
class CallPiece:
    index: int
    text: str


@dataclass(frozen=True, slots=True)
class Finished:
    reason: Finish
    usage: dict[str, Any] | None = None
    """The service's own usage object. What its numbers mean is the vendor's business."""
    tokens: TokenCount | None = None
    """The same, in our classes; filled in by the exchange. ``None``: the service reported none."""


Event = Started | TextPiece | ThinkingPiece | CallStarted | CallPiece | Finished


@dataclass(frozen=True, slots=True)
class Reply:
    """A whole answer."""

    id: str
    model: str
    parts: tuple[Text | Thinking | ToolCall, ...]
    finish: Finished


def collect(events: Iterable[Event]) -> Reply:
    """The whole answer from its pieces, in the order they came."""
    started = Started("", "")
    finish = Finished("end")
    parts: list[Text | Thinking | ToolCall] = []
    calls: dict[int, int] = {}
    for event in events:
        last = parts[-1] if parts else None
        match event:
            case Started():
                started = event
            case TextPiece(text):
                if isinstance(last, Text):
                    parts[-1] = Text(last.text + text)
                else:
                    parts.append(Text(text))
            case ThinkingPiece(text, signature, hidden, origin):
                # A signature ends a block of reasoning; what follows it is the next block.
                if isinstance(last, Thinking) and not (last.signature or last.hidden or hidden):
                    parts[-1] = Thinking(last.text + text, signature, "", origin)
                else:
                    parts.append(Thinking(text, signature, hidden, origin))
            case CallStarted(index, call_id, name):
                calls[index] = len(parts)
                parts.append(ToolCall(call_id, name, ""))
            case CallPiece(index, text):
                call = parts[calls[index]]
                if isinstance(call, ToolCall):
                    parts[calls[index]] = replace(call, arguments=call.arguments + text)
            case Finished():
                finish = event
    return Reply(started.id, started.model, tuple(parts), finish)


# ------------------------------------------------------------------ putting a history in order

NO_RESULT = "（没有结果）"


def merged(messages: Iterable[Message]) -> list[Message]:
    """Consecutive messages of one speaker become one. Empty ones go."""
    out: list[Message] = []
    for message in messages:
        if not message.parts:
            continue
        if out and out[-1].role == message.role != "system":
            out[-1] = Message(message.role, out[-1].parts + message.parts)
        else:
            out.append(message)
    return out


def paired(messages: Iterable[Message]) -> list[Message]:
    """Every tool call is followed by its result, results come first in their message, and no result
    stands alone. Services refuse a conversation in which a call was interrupted; clients send such
    ones."""
    out: list[Message] = []
    waiting: list[str] = []
    held: list[Message] = []  # instructions that came between a call and its result

    def answer(results: dict[str, ToolResult]) -> list[Part]:
        return [results.pop(id, None) or ToolResult(id, (Text(NO_RESULT),)) for id in waiting]

    for message in merged(messages):
        if message.role == "user":
            results = {part.call_id: part for part in message.parts if isinstance(part, ToolResult)}
            first = answer(results)
            # A result without its call can only be told as text.
            lost = [part for result in results.values() for part in result.parts]
            rest = [part for part in message.parts if not isinstance(part, ToolResult)]
            out += [Message("user", (*first, *lost, *rest)), *held]
            waiting, held = [], []
        elif message.role == "system" and waiting:
            held.append(message)
        else:
            if waiting:
                out += [Message("user", tuple(answer({}))), *held]
                waiting, held = [], []
            if message.role == "assistant":
                waiting = [part.id for part in message.parts if isinstance(part, ToolCall)]
            out.append(message)
    if waiting:
        out += [Message("user", tuple(answer({}))), *held]
    return merged(out)
