"""A scripted model service for the gateway tests: it answers what it is told to, in any protocol,
and remembers every request. Nothing leaves the process."""

import asyncio
import json
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx2


@dataclass
class Script:
    """One answer. ``events`` make a stream, ``body`` a whole answer."""

    events: list[Any] = field(default_factory=list)
    """Objects (sent as ``data:``), ``(name, object)`` pairs, raw strings, or a number of seconds to
    wait. An exception breaks the connection there."""
    body: Any = None
    status: int = 200
    headers: dict[str, str] = field(default_factory=dict)
    error: Exception | None = None
    """Raised instead of answering."""
    cut: int = 0
    """Send the stream in pieces of this many bytes, wherever they fall."""


class _Stream(httpx2.AsyncByteStream):
    def __init__(self, script: Script) -> None:
        self.script = script
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for item in self.script.events:
            if isinstance(item, Exception):
                raise item
            if isinstance(item, int | float):
                await asyncio.sleep(item)
                continue
            data = _encode(item)
            size = self.script.cut or len(data)
            for start in range(0, len(data), size):
                yield data[start : start + size]

    async def aclose(self) -> None:
        self.closed = True


def _encode(item: Any) -> bytes:
    if isinstance(item, str):
        return item.encode()
    name = ""
    if isinstance(item, tuple):
        name, item = item
    head = f"event: {name}\n" if name else ""
    return f"{head}data: {json.dumps(item, ensure_ascii=False)}\n\n".encode()


@dataclass
class FakeService:
    scripts: list[Script] = field(default_factory=list)
    requests: list[httpx2.Request] = field(default_factory=list)
    streams: list[_Stream] = field(default_factory=list)

    @property
    def bodies(self) -> list[dict[str, Any]]:
        return [json.loads(request.content) for request in self.requests]

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        script = self.scripts.pop(0)
        if script.error is not None:
            raise script.error
        if script.events:
            stream = _Stream(script)
            self.streams.append(stream)
            headers = {"content-type": "text/event-stream", **script.headers}
            return httpx2.Response(script.status, headers=headers, stream=stream)
        if isinstance(script.body, str):
            return httpx2.Response(script.status, headers=script.headers, text=script.body)
        return httpx2.Response(script.status, headers=script.headers, json=script.body)

    def client(self) -> httpx2.AsyncClient:
        return httpx2.AsyncClient(transport=httpx2.MockTransport(self.handle))


# ------------------------------------------------------------------ what services send


def chat_stream(
    *deltas: dict[str, Any], finish: str = "stop", usage: dict[str, Any] | None = None, model: str = "m-1"
) -> list[Any]:
    head = {"id": "chatcmpl-1", "object": "chat.completion.chunk", "created": 1, "model": model}
    events: list[Any] = [
        {**head, "choices": [{"index": 0, "delta": delta, "finish_reason": None}]} for delta in deltas
    ]
    events.append({**head, "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]})
    if usage is not None:
        events.append({**head, "choices": [], "usage": usage})
    return [*events, "data: [DONE]\n\n"]


CHAT_USAGE = {
    "prompt_tokens": 100,
    "completion_tokens": 20,
    "total_tokens": 120,
    "prompt_tokens_details": {"cached_tokens": 40},
    "completion_tokens_details": {"reasoning_tokens": 5},
}


def _named(events: list[dict[str, Any]]) -> list[Any]:
    return [(event["type"], event) for event in events]


def messages_stream(
    *blocks: dict[str, Any],
    stop: str = "end_turn",
    usage: dict[str, Any] | None = None,
    model: str = "claude-x",
) -> list[Any]:
    """Blocks as they end up in the answer; each is sent in two pieces."""
    counts = usage or {"input_tokens": 50, "cache_read_input_tokens": 40, "cache_creation_input_tokens": 10}
    message = {"id": "msg_1", "model": model, "content": [], "usage": {**counts, "output_tokens": 1}}
    events: list[dict[str, Any]] = [{"type": "message_start", "message": message}, {"type": "ping"}]
    for index, block in enumerate(blocks):
        empty = dict(block)
        deltas: list[dict[str, Any]] = []
        match block["type"]:
            case "text":
                empty["text"] = ""
                deltas = [{"type": "text_delta", "text": piece} for piece in _halves(block["text"])]
            case "thinking":
                empty |= {"thinking": "", "signature": ""}
                deltas = [{"type": "thinking_delta", "thinking": p} for p in _halves(block["thinking"])]
                deltas.append({"type": "signature_delta", "signature": block["signature"]})
            case "tool_use":
                empty["input"] = {}
                raw = json.dumps(block["input"], ensure_ascii=False)
                deltas = [{"type": "input_json_delta", "partial_json": piece} for piece in _halves(raw)]
        events.append({"type": "content_block_start", "index": index, "content_block": empty})
        events += [{"type": "content_block_delta", "index": index, "delta": delta} for delta in deltas]
        events.append({"type": "content_block_stop", "index": index})
    delta = {"stop_reason": stop, "stop_sequence": None}
    events.append({"type": "message_delta", "delta": delta, "usage": {"output_tokens": 20}})
    events.append({"type": "message_stop"})
    return _named(events)


RESPONSES_USAGE = {
    "input_tokens": 100,
    "input_tokens_details": {"cached_tokens": 40},
    "output_tokens": 20,
    "output_tokens_details": {"reasoning_tokens": 5},
    "total_tokens": 120,
}


def responses_stream(
    *items: dict[str, Any],
    status: str = "completed",
    usage: dict[str, Any] | None = None,
    model: str = "gpt-x",
) -> list[Any]:
    frame = {"id": "resp_1", "object": "response", "status": "in_progress", "model": model, "output": []}
    events: list[dict[str, Any]] = [{"type": "response.created", "response": frame}]
    for place, item in enumerate(items):
        where = {"output_index": place, "item_id": f"it_{place}"}
        empty = dict(item)
        pieces: list[dict[str, Any]] = []
        match item["type"]:
            case "message":
                empty["content"] = []
                said = item["content"][0]["text"]
                pieces = [{"type": "response.output_text.delta", "delta": p} for p in _halves(said)]
            case "reasoning":
                empty |= {"summary": [], "encrypted_content": None}
                thought = "".join(part["text"] for part in item["summary"])
                kind = "response.reasoning_summary_text.delta"
                pieces = [{"type": kind, "delta": p} for p in _halves(thought)] if thought else []
            case "function_call":
                empty["arguments"] = ""
                kind = "response.function_call_arguments.delta"
                pieces = [{"type": kind, "delta": p} for p in _halves(item["arguments"])]
        events.append({"type": "response.output_item.added", "item": empty, **where})
        events += [piece | where for piece in pieces]
        events.append({"type": "response.output_item.done", "item": item, **where})
    end = {**frame, "status": status, "output": list(items), "usage": usage or RESPONSES_USAGE}
    if status == "incomplete":
        end["incomplete_details"] = {"reason": "max_output_tokens"}
    events.append({"type": f"response.{status}", "response": end})
    return _named(events)


GENERATE_USAGE = {
    "promptTokenCount": 100,
    "cachedContentTokenCount": 40,
    "candidatesTokenCount": 15,
    "thoughtsTokenCount": 5,
    "totalTokenCount": 120,
}


def generate_stream(
    *parts: dict[str, Any],
    finish: str = "STOP",
    usage: dict[str, Any] | None = None,
    model: str = "gemini-x",
) -> list[Any]:
    """One event for every half of a text and for every other part; the last one has nothing to say."""
    head = {"responseId": "resp_g", "modelVersion": model}
    pieces: list[dict[str, Any]] = []
    for part in parts:
        text = part.get("text")
        pieces += [part | {"text": half} for half in _halves(text)] if text else [part]
    events: list[Any] = [
        head | {"candidates": [{"content": {"role": "model", "parts": [piece]}, "index": 0}]}
        for piece in pieces
    ]
    end = {"content": {"role": "model", "parts": [{"text": ""}]}, "finishReason": finish, "index": 0}
    return [*events, head | {"candidates": [end], "usageMetadata": usage or GENERATE_USAGE}]


def _halves(text: str) -> list[str]:
    middle = len(text) // 2
    return [piece for piece in (text[:middle], text[middle:]) if piece]


# ------------------------------------------------------------------ reading what a client gets


def read_stream(raw: bytes) -> list[tuple[str, Any]]:
    """The events of a stream: name and object (or text, for ``[DONE]``)."""
    found: list[tuple[str, Any]] = []
    for block in raw.decode().split("\n\n"):
        name, data = "", []
        for line in block.split("\n"):
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                data.append(line[6:])
        if data:
            joined = "\n".join(data)
            found.append((name, json.loads(joined) if joined.startswith("{") else joined))
    return found
