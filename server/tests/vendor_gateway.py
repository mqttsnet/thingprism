"""Sends typical requests through one vendor's gateway part, for that vendor's own test file."""

import asyncio
import json
from dataclasses import dataclass
from typing import Any

from thingprism.integrations.llm.conversation import Text, collect
from thingprism.integrations.llm.exchange import CODECS, Outcome, Target, send
from thingprism.integrations.llm.shapes import Protocol
from thingprism.integrations.llm.sse import Decoder
from thingprism.integrations.llm.upstream import Upstream

from .llm_fakes import (
    CHAT_USAGE,
    FakeService,
    Script,
    chat_stream,
    generate_stream,
    messages_stream,
    responses_stream,
)

KEY = "sk-canary-0123456789abcdef"
SCHEMA = {"type": "object", "properties": {"path": {"type": "string"}}}

CODEX: dict[str, Any] = {
    "model": "m",
    "instructions": "You are Codex.",
    "input": [
        {"role": "user", "content": [{"type": "input_text", "text": "read a.py"}]},
        {
            "type": "reasoning",
            "summary": [{"type": "summary_text", "text": "look"}],
            "encrypted_content": "Z",
        },
        {"type": "function_call", "call_id": "call_1", "name": "read", "arguments": '{"path":"a.py"}'},
        {"type": "function_call_output", "call_id": "call_1", "output": "print(1)"},
    ],
    "tools": [{"type": "function", "name": "read", "parameters": SCHEMA}],
    "tool_choice": "auto",
    "parallel_tool_calls": True,
    "reasoning": {"effort": "xhigh"},
    "temperature": 0.2,
    "stream": True,
}
"""A step of Codex: it called a tool and hands in the result."""

CLAUDE: dict[str, Any] = {
    "model": "m",
    "max_tokens": 32000,
    "system": [{"type": "text", "text": "You are Claude Code."}],
    "messages": [
        {"role": "user", "content": "read a.py"},
        {
            "role": "assistant",
            "content": [
                {"type": "thinking", "thinking": "look", "signature": "S"},
                {"type": "tool_use", "id": "toolu_1", "name": "read", "input": {"path": "a.py"}},
            ],
        },
        {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": "toolu_1", "content": "print(1)"}],
        },
    ],
    "tools": [{"name": "read", "input_schema": SCHEMA}],
    "thinking": {"type": "adaptive"},
    "output_config": {"effort": "high"},
    "stream": True,
}
"""The same step of Claude Code."""

GEMINI: dict[str, Any] = {
    "model": "m",
    "stream": True,
    "systemInstruction": {"role": "user", "parts": [{"text": "You are Gemini CLI."}]},
    "contents": [
        {"role": "user", "parts": [{"text": "read a.py"}]},
        {
            "role": "model",
            "parts": [
                {
                    "functionCall": {"id": "read__1", "name": "read", "args": {"path": "a.py"}},
                    "thoughtSignature": "skip_thought_signature_validator",
                }
            ],
        },
        {
            "role": "user",
            "parts": [
                {"functionResponse": {"id": "read__1", "name": "read", "response": {"output": "print(1)"}}}
            ],
        },
    ],
    "tools": [{"functionDeclarations": [{"name": "read", "parametersJsonSchema": SCHEMA}]}],
    "generationConfig": {
        "temperature": 1,
        "topP": 0.95,
        "topK": 64,
        "thinkingConfig": {"includeThoughts": True, "thinkingLevel": "HIGH"},
    },
}
"""The same step of Gemini CLI."""

CHAT: dict[str, Any] = {"model": "m", "messages": [{"role": "user", "content": "hi"}], "stream": True}
REQUESTS: dict[Protocol, dict[str, Any]] = {
    "responses": CODEX,
    "messages": CLAUDE,
    "chat": CHAT,
    "generate": GEMINI,
}


@dataclass
class Sent:
    url: str
    headers: dict[str, str]
    body: dict[str, Any]
    outcome: Outcome
    said: str
    """The text the client reads."""


def answer(protocol: Protocol) -> Script:
    """A plain answer in the vendor's protocol: it says "done"."""
    match protocol:
        case "chat":
            return Script(chat_stream({"content": "done"}, usage=CHAT_USAGE))
        case "messages":
            return Script(messages_stream({"type": "text", "text": "done"}))
        case "responses":
            item = {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "done"}],
            }
            return Script(responses_stream(item))
        case "generate":
            return Script(generate_stream({"text": "done"}))


def ask(
    vendor: Upstream,
    client: Protocol,
    model: str = "model-1",
    *,
    script: Script | None = None,
    base_url: str | None = None,
    body: dict[str, Any] | None = None,
    **changes: Any,
) -> Sent:
    """What the vendor is sent when a client of a protocol asks for ``model``."""

    async def run() -> Sent:
        service = FakeService([script or answer(vendor.protocol(client, model))])
        async with service.client() as http:
            asked = json.loads(json.dumps((body or REQUESTS[client]) | changes))
            reply = await send(http, Target(vendor, model, KEY, base_url), client, asked)
            assert reply.chunks is not None
            raw = b"".join([chunk async for chunk in reply.chunks])
            request = service.requests[0]
            reader, decoder = CODECS[client].reader(), Decoder()
            events = [found for event in decoder.feed(raw) for found in reader.feed(event)]
            said = "".join(p.text for p in collect([*events, *reader.finish()]).parts if isinstance(p, Text))
            return Sent(str(request.url), dict(request.headers), service.bodies[0], reply.outcome, said)

    return asyncio.run(run())


def says_done(vendor: Upstream) -> None:
    """Every kind of client gets an answer, with its tokens, from the vendor's own address."""
    for client in REQUESTS:
        sent = ask(vendor, client)
        assert sent.said == "done" and sent.outcome.tokens is not None, client
        spoken = vendor.protocol(client, "model-1")
        path, _ = CODECS[spoken].addressed({"model": "model-1", "stream": True})
        assert sent.url == vendor.addresses[spoken] + path
        if spoken == "generate":  # both stand in the address
            assert "model" not in sent.body and "stream" not in sent.body
        else:
            assert sent.body["model"] == "model-1" and sent.body["stream"] is True
