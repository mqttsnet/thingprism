"""The protocols of the gateway mean the same: requests, whole answers and streams, in every
direction, with tools, pictures and reasoning."""

import asyncio
import json
from dataclasses import replace
from typing import Any

import pytest

from thingprism.core.schemas import TokenCount
from thingprism.integrations.llm.conversation import (
    NO_RESULT,
    CallPiece,
    CallStarted,
    Finished,
    Image,
    Message,
    OutputFormat,
    Reply,
    Request,
    Started,
    Text,
    TextPiece,
    Thinking,
    ThinkingPiece,
    Tool,
    ToolCall,
    ToolResult,
    collect,
    paired,
)
from thingprism.integrations.llm.errors import RequestError
from thingprism.integrations.llm.exchange import CODECS, Target, send
from thingprism.integrations.llm.shapes import PROTOCOLS, Protocol
from thingprism.integrations.llm.sse import Decoder, dumps
from thingprism.integrations.llm.upstream import Upstream

from .llm_fakes import (
    CHAT_USAGE,
    RESPONSES_USAGE,
    FakeService,
    Script,
    chat_stream,
    generate_stream,
    messages_stream,
    read_stream,
    responses_stream,
)

PIXEL = "iVBORw0KGgo="
SCHEMA = {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}

# ------------------------------------------------------------------ one conversation, three ways

ASKED: dict[Protocol, dict[str, Any]] = {
    "chat": {
        "model": "any",
        "messages": [
            {"role": "system", "content": "Be brief."},
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "看看这张图"},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{PIXEL}"}},
                ],
            },
            {
                "role": "assistant",
                "content": "I will look.",
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": '{"path":"a.py"}'},
                    },
                    {
                        "id": "call_2",
                        "type": "function",
                        "function": {"name": "read_file", "arguments": '{"path":"b.py"}'},
                    },
                ],
            },
            {"role": "tool", "tool_call_id": "call_1", "content": "print(1)"},
            {"role": "tool", "tool_call_id": "call_2", "content": "no such file"},
            {"role": "user", "content": "Go on."},
        ],
        "tools": [
            {
                "type": "function",
                "function": {"name": "read_file", "description": "Reads a file", "parameters": SCHEMA},
            }
        ],
        "tool_choice": "auto",
        "parallel_tool_calls": False,
        "max_tokens": 500,
        "reasoning_effort": "high",
        "stream": True,
        "stream_options": {"include_usage": True},
    },
    "responses": {
        "model": "any",
        "instructions": "Be brief.",
        "input": [
            {
                "type": "message",
                "role": "user",
                "content": [
                    {"type": "input_text", "text": "看看这张图"},
                    {"type": "input_image", "image_url": f"data:image/png;base64,{PIXEL}"},
                ],
            },
            {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "I will look."}],
            },
            {
                "type": "function_call",
                "call_id": "call_1",
                "name": "read_file",
                "arguments": '{"path":"a.py"}',
            },
            {
                "type": "function_call",
                "call_id": "call_2",
                "name": "read_file",
                "arguments": '{"path":"b.py"}',
            },
            {"type": "function_call_output", "call_id": "call_1", "output": "print(1)"},
            {"type": "function_call_output", "call_id": "call_2", "output": "no such file"},
            {"role": "user", "content": "Go on."},
        ],
        "tools": [
            {"type": "function", "name": "read_file", "description": "Reads a file", "parameters": SCHEMA}
        ],
        "tool_choice": "auto",
        "parallel_tool_calls": False,
        "max_output_tokens": 500,
        "reasoning": {"effort": "high"},
        "stream": True,
    },
    "messages": {
        "model": "any",
        "system": [{"type": "text", "text": "Be brief.", "cache_control": {"type": "ephemeral"}}],
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "看看这张图"},
                    {
                        "type": "image",
                        "source": {"type": "base64", "media_type": "image/png", "data": PIXEL},
                    },
                ],
            },
            {
                "role": "assistant",
                "content": [
                    {"type": "text", "text": "I will look."},
                    {"type": "tool_use", "id": "call_1", "name": "read_file", "input": {"path": "a.py"}},
                    {"type": "tool_use", "id": "call_2", "name": "read_file", "input": {"path": "b.py"}},
                ],
            },
            {
                "role": "user",
                "content": [
                    {"type": "tool_result", "tool_use_id": "call_1", "content": "print(1)"},
                    {
                        "type": "tool_result",
                        "tool_use_id": "call_2",
                        "content": [{"type": "text", "text": "no such file"}],
                    },
                    {"type": "text", "text": "Go on."},
                ],
            },
        ],
        "tools": [{"name": "read_file", "description": "Reads a file", "input_schema": SCHEMA}],
        "tool_choice": {"type": "auto", "disable_parallel_tool_use": True},
        "max_tokens": 500,
        "thinking": {"type": "adaptive"},
        "output_config": {"effort": "high"},
        "stream": True,
    },
    "generate": {
        "model": "any",
        "stream": True,
        "systemInstruction": {"parts": [{"text": "Be brief."}]},
        "contents": [
            {
                "role": "user",
                "parts": [
                    {"text": "看看这张图"},
                    {"inlineData": {"mimeType": "image/png", "data": PIXEL}},
                ],
            },
            {
                "role": "model",
                "parts": [
                    {"text": "I will look."},
                    {"functionCall": {"id": "call_1", "name": "read_file", "args": {"path": "a.py"}}},
                    {"functionCall": {"id": "call_2", "name": "read_file", "args": {"path": "b.py"}}},
                ],
            },
            {
                "role": "user",
                "parts": [
                    {
                        "functionResponse": {
                            "id": "call_1",
                            "name": "read_file",
                            "response": {"output": "print(1)"},
                        }
                    },
                    {
                        "functionResponse": {
                            "id": "call_2",
                            "name": "read_file",
                            "response": {"output": "no such file"},
                        }
                    },
                    {"text": "Go on."},
                ],
            },
        ],
        "tools": [
            {
                "functionDeclarations": [
                    {
                        "name": "read_file",
                        "description": "Reads a file",
                        "parameters": {
                            "type": "OBJECT",
                            "properties": {"path": {"type": "STRING"}},
                            "required": ["path"],
                        },
                    }
                ]
            }
        ],
        "toolConfig": {"functionCallingConfig": {"mode": "AUTO"}},
        "generationConfig": {
            "maxOutputTokens": 500,
            "thinkingConfig": {"thinkingLevel": "HIGH", "includeThoughts": True},
        },
    },
}

MEANT = Request(
    model="any",
    system="Be brief.",
    messages=(
        Message("user", (Text("看看这张图"), Image("image/png", PIXEL))),
        Message(
            "assistant",
            (
                Text("I will look."),
                ToolCall("call_1", "read_file", '{"path":"a.py"}'),
                ToolCall("call_2", "read_file", '{"path":"b.py"}'),
            ),
        ),
        Message(
            "user",
            (
                ToolResult("call_1", (Text("print(1)"),)),
                ToolResult("call_2", (Text("no such file"),)),
                Text("Go on."),
            ),
        ),
    ),
    tools=(Tool("read_file", "Reads a file", SCHEMA, original="read_file"),),
    tool_choice="auto",
    parallel_tools=False,
    max_tokens=500,
    effort="high",
    stream=True,
)


def _meant(*protocols: Protocol) -> Request:
    """``generate`` has no word for "only one tool at a time"."""
    return replace(MEANT, parallel_tools=None) if "generate" in protocols else MEANT


def _normal(request: Request) -> Request:
    """Without the differences that do not matter: messages split in several, ``strict`` spelled out."""

    def loose(tool: Tool) -> Tool:
        return replace(tool, strict=tool.strict or None)

    choice = request.tool_choice
    return replace(
        request,
        messages=tuple(paired(request.messages)),
        tools=tuple(loose(tool) for tool in request.tools),
        tool_choice=loose(choice) if isinstance(choice, Tool) else choice,
        wants_usage=True,
        wants_thoughts=True,
    )


@pytest.mark.parametrize("protocol", PROTOCOLS)
def test_every_protocol_reads_the_same_request(protocol: Protocol) -> None:
    assert _normal(CODECS[protocol].read_request(ASKED[protocol])) == _meant(protocol)


@pytest.mark.parametrize("protocol", PROTOCOLS)
def test_a_request_survives_being_written_and_read(protocol: Protocol) -> None:
    codec, meant = CODECS[protocol], _meant(protocol)
    written = json.loads(json.dumps(codec.write_request(meant)))
    assert _normal(codec.read_request(written)) == meant
    # Other settings, in every way the protocols share them.
    for changes in (
        {"tool_choice": MEANT.tools[0]},
        {"tool_choice": "any", "parallel_tools": None},
        {"output": OutputFormat(SCHEMA, "answer", None), "tools": (), "tool_choice": None},
        {"temperature": 0.5, "top_p": 0.9, "effort": None, "stream": False},
    ):
        wanted = replace(meant, **changes)
        if not wanted.tools:
            wanted = replace(wanted, parallel_tools=None)
        found = _normal(codec.read_request(json.loads(json.dumps(codec.write_request(wanted)))))
        if found.output is not None:
            found = replace(found, output=OutputFormat(found.output.schema, "answer", None))
        assert found == wanted, changes


# ------------------------------------------------------------------ one answer, three ways

CALLS = (("call_9", "read_file", {"path": "c.py"}), ("call_10", "read_file", {"path": "d.py"}))
"""The answer: thinks "先想一想", says "你好，世界" and calls two tools."""
COUNT = TokenCount.of(input=60, cache_read=40, output=20, reasoning=5)
COUNT_MESSAGES = TokenCount.of(input=50, cache_read=40, cache_write=10, output=20)


def _answered(protocol: Protocol) -> Script:
    match protocol:
        case "chat":
            pieces: list[dict[str, Any]] = [
                {"role": "assistant", "content": ""},
                {"reasoning_content": "先想"},
                {"reasoning_content": "一想"},
                {"content": "你好，"},
                {"content": "世界"},
            ]
            # The second call begins before the first is complete.
            for index, (id, name, _args) in enumerate(CALLS):
                function = {"name": name, "arguments": ""}
                pieces.append(
                    {"tool_calls": [{"index": index, "id": id, "type": "function", "function": function}]}
                )
            for index, (_id, _name, args) in enumerate(CALLS):
                for piece in (dumps(args)[:5], dumps(args)[5:]):
                    pieces.append({"tool_calls": [{"index": index, "function": {"arguments": piece}}]})
            return Script(chat_stream(*pieces, finish="tool_calls", usage=CHAT_USAGE), cut=7)
        case "messages":
            blocks: list[dict[str, Any]] = [
                {"type": "thinking", "thinking": "先想一想", "signature": "SIG=="},
                {"type": "text", "text": "你好，世界"},
            ]
            blocks += [{"type": "tool_use", "id": id, "name": n, "input": args} for id, n, args in CALLS]
            return Script(messages_stream(*blocks, stop="tool_use"), cut=11)
        case "responses":
            items: list[dict[str, Any]] = [
                {
                    "type": "reasoning",
                    "summary": [{"type": "summary_text", "text": "先想一想"}],
                    "encrypted_content": "SIG==",
                },
                {
                    "type": "message",
                    "role": "assistant",
                    "content": [{"type": "output_text", "text": "你好，世界"}],
                },
            ]
            items += [
                {"type": "function_call", "call_id": id, "name": n, "arguments": dumps(args)}
                for id, n, args in CALLS
            ]
            return Script(responses_stream(*items), cut=13)
        case "generate":
            calls: list[dict[str, Any]] = [
                {"functionCall": {"id": id, "name": n, "args": args}} for id, n, args in CALLS
            ]
            calls[0]["thoughtSignature"] = "SIG=="
            thought = {"text": "先想一想", "thought": True}
            return Script(generate_stream(thought, {"text": "你好，世界"}, *calls), cut=17)


def _heard(protocol: Protocol, raw: bytes) -> Reply:
    """What a client of this protocol understands."""
    reader, decoder = CODECS[protocol].reader(), Decoder()
    events = [found for event in decoder.feed(raw) for found in reader.feed(event)]
    return collect([*events, *reader.finish()])


class _Service(Upstream):
    """Speaks one protocol, by the letter."""

    efforts = ("low", "medium", "high")
    keeps_reasoning = True

    def __init__(self, protocol: Protocol) -> None:
        self.addresses = {protocol: "https://service.test" + ("" if protocol == "generate" else "/v1")}


def _calls(parts: Any) -> list[tuple[str, str, Any]]:
    return [(part.id, part.name, json.loads(part.arguments)) for part in parts if isinstance(part, ToolCall)]


def _exchange(client: Protocol, upstream: Protocol, script: Script, **changes: Any) -> tuple[Any, ...]:
    """Send the common request; the service, the outcome and what the client got."""

    async def run() -> tuple[Any, ...]:
        service = FakeService([script])
        async with service.client() as http:
            target = Target(_Service(upstream), "real-model", "sk-canary-0123456789")
            answer = await send(http, target, client, ASKED[client] | changes)
            if answer.chunks is None:
                return service, answer.outcome, answer.body
            raw = b"".join([chunk async for chunk in answer.chunks])
            return service, answer.outcome, raw

    return asyncio.run(run())


@pytest.mark.parametrize("upstream", PROTOCOLS)
@pytest.mark.parametrize("client", PROTOCOLS)
def test_streams_in_every_direction(client: Protocol, upstream: Protocol) -> None:
    service, outcome, raw = _exchange(client, upstream, _answered(upstream))
    reply = _heard(client, raw)
    thought, said, *calls = reply.parts
    assert isinstance(thought, Thinking) and thought.text == "先想一想" and said == Text("你好，世界")
    assert _calls(calls) == list(CALLS)
    assert reply.finish.reason == "tools"
    assert outcome.complete and outcome.failure is None and outcome.first_output_ms is not None
    assert outcome.tokens == (COUNT_MESSAGES if upstream == "messages" else COUNT)
    assert outcome.protocol == upstream and outcome.response_id and outcome.usage

    (request,) = service.requests
    path, body = str(request.url), service.bodies[0]
    assert request.url.host == "service.test"
    if upstream == "generate":  # what the others say in the request, it says in the address
        assert path == "https://service.test/v1beta/models/real-model:streamGenerateContent?alt=sse"
        body |= {"model": "real-model", "stream": True}
    assert body["model"] == "real-model"
    # What the service was asked means the same as what the client asked.
    asked = _normal(CODECS[upstream].read_request(body))
    assert replace(asked, model="any") == _meant(client, upstream)
    key = [request.headers.get(name, "") for name in ("authorization", "x-api-key", "x-goog-api-key")]
    assert "sk-canary-0123456789" in "".join(key) and "canary" not in path


@pytest.mark.parametrize("upstream", PROTOCOLS)
@pytest.mark.parametrize("client", PROTOCOLS)
def test_whole_answers_in_every_direction(client: Protocol, upstream: Protocol) -> None:
    """The service may answer in one piece or, when it ignores the wish, as a stream."""
    count = COUNT_MESSAGES if upstream == "messages" else COUNT
    reply = Reply(
        "id_1",
        "real-model",
        (
            Thinking("想", "SIG==", "", upstream),
            Text("你好"),
            ToolCall("call_9", "read_file", '{"path":"c.py"}'),
        ),
        Finished("tools", tokens=count),
    )
    whole = Script(body=CODECS[upstream].write_reply(reply, MEANT))
    for script in (whole, _answered(upstream)):
        _, outcome, body = _exchange(client, upstream, script, stream=False)
        heard = collect(CODECS[client].read_reply(json.loads(json.dumps(body))))
        # A seal that stands by itself belongs to the call after it.
        parts = [part for part in heard.parts if not isinstance(part, Thinking) or part.text]
        assert [type(part) for part in parts[:3]] == [Thinking, Text, ToolCall]
        assert heard.finish.reason == "tools" and outcome.tokens is not None
        assert outcome.tokens.total == count.total and outcome.complete


def test_the_seal_of_reasoning_comes_back_unchanged() -> None:
    """Claude wants its thinking back with the signature, although the client speaks Responses."""
    _, _, raw = _exchange("responses", "messages", _answered("messages"))
    output = read_stream(raw)[-1][1]["response"]["output"]
    sealed = output[0]["encrypted_content"]
    assert output[0]["type"] == "reasoning" and "SIG==" in sealed and sealed != "SIG=="
    history = [*ASKED["responses"]["input"], *output]
    history += [
        {"type": "function_call_output", "call_id": item["call_id"], "output": "ok"} for item in output[2:]
    ]
    script = Script(messages_stream({"type": "text", "text": "done"}))
    service, _, _ = _exchange("responses", "messages", script, input=history)
    said = [m for m in service.bodies[0]["messages"] if m["role"] == "assistant"][-1]["content"]
    assert said[0] == {"type": "thinking", "thinking": "先想一想", "signature": "SIG=="}

    # Another service cannot use that seal, and the client's own service must not see it either.
    script = Script(chat_stream({"content": "done"}))
    service, _, _ = _exchange("responses", "chat", script, input=history)
    assert "SIG==" not in json.dumps(service.bodies[0]) and "先想一想" in json.dumps(
        service.bodies[0], ensure_ascii=False
    )
    script = Script(responses_stream({"type": "message", "content": [{"type": "output_text", "text": "x"}]}))
    service, _, _ = _exchange("responses", "responses", script, input=history)
    assert "SIG==" not in json.dumps(service.bodies[0])


def test_hidden_reasoning_travels_too() -> None:
    hidden = {"type": "redacted_thinking", "data": "HIDDEN=="}
    script = Script(messages_stream(hidden, {"type": "text", "text": "ok"}))
    _, _, raw = _exchange("responses", "messages", script)
    output = read_stream(raw)[-1][1]["response"]["output"]
    request = CODECS["responses"].read_request(
        {"model": "m", "input": [{"role": "user", "content": "x"}, *output]}
    )
    assert Thinking(hidden="HIDDEN==", origin="messages") in request.messages[1].parts


# ------------------------------------------------------------------ the letter of each protocol


def test_the_events_of_a_responses_stream() -> None:
    _, _, raw = _exchange("responses", "chat", _answered("chat"))
    events = read_stream(raw)
    assert all(name == data["type"] for name, data in events)
    assert [data["sequence_number"] for _, data in events] == list(range(len(events)))
    kinds = [name.removeprefix("response.") for name, _ in events]
    text = ["output_text.delta", "output_text.delta", "output_text.done"]
    assert kinds[:2] == ["created", "in_progress"] and kinds[-1] == "completed"
    start = kinds.index("content_part.added")
    assert kinds[start - 1] == "output_item.added"
    assert kinds[start + 1 : start + 6] == [*text, "content_part.done", "output_item.done"]
    done = [data["item"] for name, data in events if name == "response.output_item.done"]
    assert [item["type"] for item in done] == ["reasoning", "message", "function_call", "function_call"]
    last = events[-1][1]["response"]
    assert last["output"] == done and last["status"] == "completed"
    assert last["usage"]["input_tokens"] == 100 and last["usage"]["input_tokens_details"] == {
        "cached_tokens": 40
    }
    assert done[2]["call_id"] == "call_9" and done[2]["id"].startswith("fc_")


def test_the_events_of_a_messages_stream() -> None:
    _, _, raw = _exchange("messages", "chat", _answered("chat"))
    events = [data for _, data in read_stream(raw)]
    assert events[0]["type"] == "message_start" and events[-1]["type"] == "message_stop"
    opened: int | None = None
    count = -1
    for event in events[1:-2]:
        match event["type"]:
            case "content_block_start":
                assert opened is None and event["index"] == count + 1
                opened = count = event["index"]
            case "content_block_delta":
                assert event["index"] == opened
            case "content_block_stop":
                assert event["index"] == opened
                opened = None
    assert opened is None and count == 3
    assert events[-2]["delta"]["stop_reason"] == "tool_use"
    assert events[-2]["usage"] == {
        "input_tokens": 60,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 40,
        "output_tokens": 20,
    }


def test_the_chunks_of_a_chat_stream() -> None:
    _, _, raw = _exchange("chat", "messages", _answered("messages"))
    chunks = [data for _, data in read_stream(raw)]
    assert chunks[-1] == "[DONE]" and chunks[-2]["choices"] == []
    assert chunks[-2]["usage"]["prompt_tokens"] == 100 and chunks[-2]["usage"]["total_tokens"] == 120
    assert chunks[-3]["choices"][0]["finish_reason"] == "tool_calls"
    assert len({chunk["id"] for chunk in chunks[:-1]}) == 1
    # Not asked for: no counts, but we have them.
    quiet = {k: v for k, v in ASKED["chat"].items() if k != "stream_options"}
    for upstream in ("messages", "chat"):

        async def run(upstream: Protocol = upstream) -> tuple[Any, bytes]:  # type: ignore[assignment]
            service = FakeService([_answered(upstream)])
            async with service.client() as http:
                answer = await send(http, Target(_Service(upstream), "m"), "chat", quiet)
                assert answer.chunks is not None
                return answer.outcome, b"".join([chunk async for chunk in answer.chunks])

        outcome, raw = asyncio.run(run())
        assert outcome.tokens is not None and outcome.tokens.total == 120
        assert b'"usage"' not in raw and b"[DONE]" in raw


def test_caching_is_asked_for_where_it_has_to_be() -> None:
    service, _, _ = _exchange("responses", "messages", _answered("messages"))
    body = service.bodies[0]
    mark = {"type": "ephemeral"}
    assert body["tools"][-1]["cache_control"] == mark and body["system"][-1]["cache_control"] == mark
    asked = [m for m in body["messages"] if m["role"] == "user"]
    assert all(message["content"][-1]["cache_control"] == mark for message in asked[-2:])
    assert json.dumps(body).count("cache_control") == 4


# ------------------------------------------------------------------ what Codex does


CODEX_TOOLS = [
    {
        "type": "custom",
        "name": "apply_patch",
        "description": "Edits files",
        "format": {"type": "grammar", "syntax": "lark", "definition": "start: begin hunk+ end"},
    },
    {"type": "function", "name": "exec", "description": "", "parameters": SCHEMA, "strict": False},
    {
        "type": "namespace",
        "name": "mcp__docs",
        "tools": [{"type": "function", "name": "search.pages", "parameters": SCHEMA}],
    },
    {"type": "web_search"},
]


@pytest.mark.parametrize("upstream", ["chat", "messages"])
def test_free_form_and_grouped_tools_are_carried_over(upstream: Protocol) -> None:
    patch = "*** Begin Patch\n*** End Patch"
    calls = [("c1", "apply_patch", {"input": patch}), ("c2", "mcp__docs__search_pages", {"path": "x"})]
    if upstream == "chat":
        pieces = [
            {
                "tool_calls": [
                    {"index": i, "id": id, "type": "function", "function": {"name": n, "arguments": dumps(a)}}
                ]
            }
            for i, (id, n, a) in enumerate(calls)
        ]
        script = Script(chat_stream(*pieces, finish="tool_calls"))
    else:
        blocks = [{"type": "tool_use", "id": id, "name": n, "input": a} for id, n, a in calls]
        script = Script(messages_stream(*blocks, stop="tool_use"))
    service, outcome, raw = _exchange("responses", upstream, script, tools=CODEX_TOOLS)
    assert outcome.dropped == ("web_search",)
    sent = json.dumps(service.bodies[0]["tools"])
    assert "lark" in sent and "mcp__docs__search_pages" in sent and "web_search" not in sent
    done = [d["item"] for name, d in read_stream(raw) if name == "response.output_item.done"]
    assert done[0]["type"] == "custom_tool_call" and done[0]["input"] == patch
    assert (done[1]["name"], done[1]["namespace"]) == ("search.pages", "mcp__docs")

    # And back again with the results.
    history = [
        {"role": "user", "content": "patch it"},
        *done,
        {"type": "custom_tool_call_output", "call_id": "c1", "output": "Done!"},
        {
            "type": "function_call_output",
            "call_id": "c2",
            "output": [{"type": "input_text", "text": "found"}],
        },
    ]
    request = CODECS["responses"].read_request({"model": "m", "input": history, "tools": CODEX_TOOLS})
    assert _calls(request.messages[1].parts + request.messages[2].parts) == calls
    assert request.messages[3].parts == (ToolResult("c1", (Text("Done!"),)),)


def test_instructions_in_the_middle_keep_their_place() -> None:
    given = [
        {"role": "developer", "content": "First rules."},
        {"role": "user", "content": "Hi"},
        {"role": "assistant", "content": "Hello"},
        {"role": "developer", "content": "Now be formal."},
        {"role": "user", "content": "Again"},
    ]
    request = CODECS["responses"].read_request({"model": "m", "instructions": "Base.", "input": given})
    assert request.system == "Base.\n\nFirst rules."
    chat = CODECS["chat"].write_request(request)["messages"]
    assert [m["role"] for m in chat] == ["system", "user", "assistant", "system", "user"]
    messages = CODECS["messages"].write_request(request)["messages"]
    assert [m["role"] for m in messages] == ["user", "assistant", "user"]
    assert "Now be formal." in messages[2]["content"][0]["text"]


@pytest.mark.parametrize("body", [{"previous_response_id": "resp_1"}, {"input": []}, {"input": ""}])
def test_what_cannot_be_carried_over_is_refused(body: dict[str, Any]) -> None:
    with pytest.raises(RequestError):
        CODECS["responses"].read_request(ASKED["responses"] | body)


@pytest.mark.parametrize(
    ("protocol", "body"),
    [
        ("chat", {}),
        ("chat", {"messages": "hi"}),
        ("chat", {"messages": [{"role": "robot", "content": "x"}]}),
        ("chat", {"messages": [{"role": "user", "content": [{"type": "input_audio"}]}]}),
        ("messages", {"messages": []}),
        ("messages", {"messages": [{"role": "tool"}]}),
        ("generate", {}),
        ("generate", {"contents": [{"role": "robot", "parts": []}]}),
        ("generate", {"contents": [{"parts": [{"text": "x"}]}], "cachedContent": "cachedContents/1"}),
        ("generate", {"contents": [{"parts": [{"inlineData": {"mimeType": "audio/mp3", "data": "eA=="}}]}]}),
        ("generate", {"contents": [{"parts": [{"file_data": {"mime_type": "image/png"}}]}]}),
        ("responses", {"input": [{"type": "item_reference", "id": "x"}]}),
        ("responses", {"input": [{"role": "user", "content": [{"type": "input_image", "file_id": "f"}]}]}),
    ],
)
def test_unreadable_requests_say_what_is_wrong(protocol: Protocol, body: dict[str, Any]) -> None:
    with pytest.raises(RequestError) as caught:
        CODECS[protocol].read_request(body)
    assert caught.value.message


# ------------------------------------------------------------------ broken histories


def test_every_call_gets_its_result_and_no_result_stands_alone() -> None:
    call, other = ToolCall("a", "f", "{}"), ToolCall("b", "f", "{}")
    result = ToolResult("a", (Text("1"),))
    missing = ToolResult("b", (Text(NO_RESULT),))
    # Interrupted: one of two results came, then the user spoke.
    assert paired([Message("assistant", (call, other)), Message("user", (Text("stop"), result))]) == [
        Message("assistant", (call, other)),
        Message("user", (result, missing, Text("stop"))),
    ]
    # The conversation ends with a call, or goes on without its result.
    assert paired([Message("assistant", (other,))])[-1] == Message("user", (missing,))
    # Instructions between a call and its result wait behind the result.
    middle = Message("system", (Text("rule"),))
    assert paired([Message("assistant", (call,)), middle, Message("user", (result,))]) == [
        Message("assistant", (call,)),
        Message("user", (result,)),
        middle,
    ]
    # A result nobody asked for is told as text.
    assert paired([Message("user", (result,))]) == [Message("user", (Text("1"),))]


def test_pictures_in_results_reach_services_that_take_only_text() -> None:
    result = ToolResult("a", (Image("image/png", PIXEL),))
    request = replace(
        MEANT, messages=(Message("assistant", (ToolCall("a", "shot", "{}"),)), Message("user", (result,)))
    )
    messages = CODECS["chat"].write_request(request)["messages"]
    assert messages[2]["role"] == "tool" and isinstance(messages[2]["content"], str)
    assert messages[3]["content"][0]["image_url"]["url"].endswith(PIXEL)
    failed = replace(
        request, messages=(request.messages[0], Message("user", (replace(result, is_error=True),)))
    )
    assert CODECS["chat"].write_request(failed)["messages"][2]["content"].startswith("Error")


# ------------------------------------------------------------------ odd services


def test_chat_services_that_number_calls_badly() -> None:
    def call(index: Any, id: str, name: str, arguments: Any) -> dict[str, Any]:
        entry: dict[str, Any] = {"function": {"name": name, "arguments": arguments}}
        if index is not None:
            entry["index"] = index
        return {"tool_calls": [entry | ({"id": id} if id else {})]}

    for deltas in (
        [call(0, "a", "f", "{}"), call(0, "b", "g", '{"x":1}')],  # every call is number 0
        [call(None, "a", "f", "{}"), call(None, "b", "g", {"x": 1})],  # no numbers, arguments as object
        [call(0, "a", "f", ""), call(0, "", "", "{}"), call(1, "b", "g", '{"x"'), call(1, "b", "g", ":1}")],
    ):
        reply = _heard("chat", b"".join(_bytes(chat_stream(*deltas, finish="stop"))))
        assert reply.parts == (ToolCall("a", "f", "{}"), ToolCall("b", "g", '{"x":1}'))
        assert reply.finish.reason == "tools"  # although it says "stop"


def _bytes(events: list[Any]) -> list[bytes]:
    from .llm_fakes import _encode

    return [_encode(event) for event in events]


def test_pieces_are_put_together_in_order() -> None:
    reply = collect(
        [
            Started("1", "m"),
            ThinkingPiece("a"),
            ThinkingPiece("b"),
            ThinkingPiece(signature="S", origin="messages"),
            ThinkingPiece("c"),
            TextPiece("x"),
            CallStarted(0, "1", "f"),
            CallPiece(0, "{"),
            CallPiece(0, "}"),
            TextPiece("y"),
            Finished("end"),
        ]
    )
    assert reply.parts == (
        Thinking("ab", "S", "", "messages"),
        Thinking("c"),
        Text("x"),
        ToolCall("1", "f", "{}"),
        Text("y"),
    )


def test_events_are_read_however_the_bytes_are_cut() -> None:
    raw = 'event: a\r\ndata: {"x":\r\ndata: "你"}\r\n\r\n: comment\n\ndata: [DONE]\n\ndata: tail'.encode()
    for size in range(1, len(raw) + 1):
        decoder = Decoder()
        found = [event for i in range(0, len(raw), size) for event in decoder.feed(raw[i : i + size])]
        found += decoder.finish()
        assert [(e.name, e.data) for e in found] == [("a", '{"x":\n"你"}'), ("", "[DONE]"), ("", "tail")]
        assert found[0].json() == {"x": "你"} and found[1].json() is None


def test_usage_shapes_agree() -> None:
    service = Upstream()
    assert service.read_usage("chat", CHAT_USAGE) == service.read_usage("responses", RESPONSES_USAGE) == COUNT
    assert service.read_usage("chat", {"prompt_tokens": 5}) is None
    assert service.read_usage("messages", {}) is None
    odd = {"prompt_tokens": 5, "completion_tokens": 1, "prompt_tokens_details": {"cached_tokens": 9}}
    assert service.read_usage("chat", odd) == TokenCount.of(cache_read=5, output=1)


def test_what_hangs_on_a_call_comes_back_to_the_same_call() -> None:
    """Two calls of one answer, each with a seal of its own, through both other protocols."""

    def call(index: int, seal: str) -> dict[str, Any]:
        function = {"name": "f", "arguments": "{}"}
        extra = {"google": {"thought_signature": seal}}
        return {"index": index, "id": f"c{index}", "function": function, "extra_content": extra}

    chat = CODECS["chat"]
    whole = {
        "choices": [{"message": {"tool_calls": [call(0, "A"), call(1, "B")]}, "finish_reason": "tool_calls"}]
    }
    reader = chat.reader()
    chunks = chat_stream({"tool_calls": [call(0, "A")]}, {"tool_calls": [call(1, "B")]}, usage=CHAT_USAGE)
    lines = [chunk if isinstance(chunk, str) else dumps(chunk) for chunk in chunks]
    raw = "".join(f"data: {line}\n\n" for line in lines).encode()
    streamed = [found for event in Decoder().feed(raw) for found in reader.feed(event)] + [*reader.finish()]
    for events in (list(chat.read_reply(whole)), streamed):
        reply = collect(events)
        for client, place in (("responses", "output"), ("messages", "content")):
            codec = CODECS[client]  # type: ignore[index]
            asked = {"responses": {"model": "m", "input": "go"}, "messages": {"model": "m", "max_tokens": 9}}
            body: dict[str, Any] = dict(asked[client])
            if client == "messages":
                body["messages"] = [{"role": "user", "content": "go"}]
            said = codec.write_reply(reply, codec.read_request(body))[place]
            first = {"role": "user", "content": "go"}
            if client == "responses":
                results = [
                    {"type": "function_call_output", "call_id": f"c{i}", "output": "x"} for i in (0, 1)
                ]
                body["input"] = [first, *said, *results]
            else:
                results = [{"type": "tool_result", "tool_use_id": f"c{i}", "content": "x"} for i in (0, 1)]
                body["messages"] = [
                    first,
                    {"role": "assistant", "content": said},
                    {"role": "user", "content": results},
                ]
            sent = chat.write_request(codec.read_request(body))
            calls = next(m for m in sent["messages"] if m.get("tool_calls"))["tool_calls"]
            seals = [c["extra_content"]["google"]["thought_signature"] for c in calls]
            assert seals == ["A", "B"], (client, calls)
