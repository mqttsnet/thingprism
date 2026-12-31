"""The letter of Google's ``generateContent``, and what is different from the other protocols: reasoning
comes back on another part, ids may be missing, and names are written in two ways."""

import base64
import json
from typing import Any

import pytest

from thingprism.core.schemas import TokenCount
from thingprism.integrations.llm.codec import StreamBroken
from thingprism.integrations.llm.conversation import (
    Document,
    Finished,
    Image,
    Message,
    Reply,
    Request,
    Text,
    Thinking,
    Tool,
    ToolCall,
    ToolResult,
    collect,
    paired,
)
from thingprism.integrations.llm.errors import RequestError
from thingprism.integrations.llm.exchange import CODECS
from thingprism.integrations.llm.sse import Decoder

from .llm_fakes import GENERATE_USAGE, Script, _encode, generate_stream, messages_stream, read_stream
from .test_llm_translation import SCHEMA, _exchange

CODEC = CODECS["generate"]
ASK = {"contents": [{"role": "user", "parts": [{"text": "x"}]}]}


def _read(**more: Any) -> Request:
    return CODEC.read_request({"model": "m"} | ASK | more)


def _heard(events: list[Any]) -> Reply:
    reader, decoder = CODEC.reader(), Decoder()
    raw = b"".join(map(_encode, events))
    found = [one for event in decoder.feed(raw) for one in reader.feed(event)]
    return collect([*found, *reader.finish()])


# ------------------------------------------------------------------ requests


def test_fields_are_read_in_either_spelling() -> None:
    request = CODEC.read_request(
        {
            "model": "m",
            "system_instruction": {"parts": [{"text": "Be brief."}]},
            "contents": [
                {
                    "parts": [
                        {"inline_data": {"mime_type": "image/png", "data": "AA=="}},
                        {"file_data": {"mime_type": "application/pdf", "file_uri": "https://x.test/a.pdf"}},
                        {"inline_data": {"mime_type": "text/plain", "data": "aGk="}},
                    ]
                }
            ],
            "tools": [{"function_declarations": [{"name": "f"}]}, {"google_search": {}}],
            "tool_config": {"function_calling_config": {"mode": "ANY", "allowed_function_names": ["f"]}},
            "generation_config": {
                "max_output_tokens": 9,
                "top_p": 0.5,
                "stop_sequences": ["END"],
                "response_mime_type": "application/json",
                "response_schema": {"type": "ARRAY", "items": {"type": "STRING"}, "max_items": "3"},
                "thinking_config": {"thinking_budget": 0},
            },
        }
    )
    pdf = Document("application/pdf", url="https://x.test/a.pdf")
    assert request.messages == (Message("user", (Image("image/png", "AA=="), pdf, Text("hi"))),)
    assert (request.system, request.max_tokens, request.top_p) == ("Be brief.", 9, 0.5)
    assert request.tool_choice == Tool("f", original="f") and request.dropped == ("google_search",)
    assert request.stop == ("END",) and request.effort == "none" and request.output is not None
    assert request.output.schema == {"type": "array", "items": {"type": "string"}, "maxItems": 3}


def test_its_own_form_of_a_schema_becomes_the_usual_one() -> None:
    parameters = {
        "type": "OBJECT",
        "propertyOrdering": ["kind", "deep"],
        "properties": {
            "kind": {"type": "STRING", "format": "enum", "enum": ["A", "B"], "nullable": True},
            "type": {"type": "STRING", "description": "a field that is called so"},
            "deep": {"any_of": [{"type": "INTEGER"}, {"type": "OBJECT", "properties": {}}]},
        },
    }
    (tool,) = _read(tools=[{"functionDeclarations": [{"name": "f", "parameters": parameters}]}]).tools
    assert tool.schema == {
        "type": "object",
        "properties": {
            "kind": {"type": ["string", "null"], "enum": ["A", "B", None]},
            "type": {"type": "string", "description": "a field that is called so"},
            "deep": {"anyOf": [{"type": "integer"}, {"type": "object", "properties": {}}]},
        },
    }


def test_nonsense_in_the_settings_is_no_reason_to_fail() -> None:
    odd = {"stopSequences": 5, "responseModalities": 7, "thinkingConfig": [], "candidateCount": "x"}
    request = _read(generationConfig=odd, tools={"a": 1}, toolConfig="x")
    assert request.stop == () and request.dropped == () and request.effort is None


def test_only_the_tools_that_are_allowed_are_offered() -> None:
    declared = [{"functionDeclarations": [{"name": name} for name in ("a", "b", "c")]}]
    calling = {"mode": "ANY", "allowedFunctionNames": ["a", "b"]}
    request = _read(tools=declared, toolConfig={"functionCallingConfig": calling})
    assert [tool.name for tool in request.tools] == ["a", "b"] and request.tool_choice == "any"
    request = _read(tools=declared, toolConfig={"functionCallingConfig": {"mode": "VALIDATED"}})
    assert len(request.tools) == 3 and request.tool_choice == "auto"


def test_names_that_others_do_not_take_come_back_as_they_were() -> None:
    name = "mcp.files:read"
    request = _read(tools=[{"functionDeclarations": [{"name": name}]}])
    assert request.tools[0].name == "mcp_files_read"
    reply = Reply("r", "m", (ToolCall("c", "mcp_files_read", "{}"),), Finished("tools"))
    said = CODEC.write_reply(reply, request)["candidates"][0]["content"]["parts"]
    assert said[0]["functionCall"]["name"] == name


def test_a_result_finds_its_call_without_an_id() -> None:
    def call(name: str) -> dict[str, Any]:
        return {"functionCall": {"name": name, "args": {}}}

    def result(name: str, **response: Any) -> dict[str, Any]:
        return {"functionResponse": {"name": name, "response": response}}

    contents = [
        {"role": "user", "parts": [{"text": "x"}]},
        {"role": "model", "parts": [call("a"), call("b"), call("a")]},
        {
            "role": "function",
            "parts": [result("b", result="2"), result("a", output="1"), result("a", error="no")],
        },
        {"role": "model", "parts": [call("a")]},
        {"role": "user", "parts": [result("a", rows=[1, 2])]},
    ]
    messages = paired(CODEC.read_request({"model": "m", "contents": contents}).messages)
    calls = [part for part in messages[1].parts if isinstance(part, ToolCall)]
    results = [part for part in messages[2].parts if isinstance(part, ToolResult)]
    assert [one.id for one in calls] == [one.call_id for one in results]
    assert [one.parts for one in results] == [(Text("1"),), (Text("2"),), (Text("no"),)]
    assert [one.is_error for one in results] == [False, False, True]
    assert messages[4].parts[0] == ToolResult("call_4", (Text('{"rows":[1,2]}'),))


def test_an_id_that_is_too_long_for_others_is_shortened_the_same_way_every_time() -> None:
    id = "run_shell_command__" + "x" * 80
    contents = [
        {"role": "model", "parts": [{"functionCall": {"id": id, "name": "f", "args": {}}}]},
        {"role": "user", "parts": [{"functionResponse": {"id": id, "name": "f", "response": {}}}]},
    ]
    call, result = (m.parts[0] for m in CODEC.read_request({"model": "m", "contents": contents}).messages)
    assert isinstance(call, ToolCall) and isinstance(result, ToolResult)
    assert call.id == result.call_id and len(call.id) <= 64


def test_what_is_written_can_be_used() -> None:
    nothing = Tool("now", schema={"type": "object", "properties": {}})
    request = Request(
        "m",
        (
            Message("assistant", (Text("Hello"),)),
            Message("system", (Text("Be formal."),)),
            Message("user", (Image(url="https://x.test/a.jpg?size=1"),)),
            Message("assistant", (ToolCall("c", "look", "{}"),)),
            Message("user", (ToolResult("c", (Text("bad"), Image("image/png", "AA==")), True),)),
        ),
        tools=(nothing, Tool("look", schema=SCHEMA)),
        stop=("1", "2", "3", "4", "5", "6"),
    )
    body = CODEC.write_request(request)
    assert [content["role"] for content in body["contents"]] == ["user", "model", "user", "model", "user"]
    rules, picture = body["contents"][2]["parts"]
    assert "Be formal." in rules["text"]
    assert picture == {"fileData": {"fileUri": "https://x.test/a.jpg?size=1", "mimeType": "image/jpeg"}}
    result = body["contents"][4]["parts"][0]["functionResponse"]
    assert result["name"] == "look" and result["response"] == {"error": "bad"} and len(result["parts"]) == 1
    now, look = body["tools"][0]["functionDeclarations"]
    assert "parametersJsonSchema" not in now and look["parametersJsonSchema"] == SCHEMA
    assert len(body["generationConfig"]["stopSequences"]) == 5


@pytest.mark.parametrize("model", ["", "..", "a/../../v1/files", "a//b"])
def test_a_name_leads_nowhere_else(model: str) -> None:
    with pytest.raises(RequestError):
        CODEC.addressed({"model": model})


def test_a_name_with_signs_stays_a_name() -> None:
    path, _ = CODEC.addressed({"model": "models/maker/gem:8b?key=x#y"})
    assert path == "/v1beta/models/maker/gem:8b%3Fkey%3Dx%23y:generateContent"


# ------------------------------------------------------------------ answers


@pytest.mark.parametrize(
    ("finish", "reason"),
    [("STOP", "end"), ("MAX_TOKENS", "length"), ("SAFETY", "refusal"), ("RECITATION", "refusal"),
     ("SOMETHING_NEW", "refusal"), ("MALFORMED_FUNCTION_CALL", "end")],
)  # fmt: skip
def test_why_it_ended(finish: str, reason: str) -> None:
    assert _heard(generate_stream({"text": "Hi"}, finish=finish)).finish.reason == reason


def test_an_answer_that_is_none_is_an_error() -> None:
    for events in (generate_stream(finish="MALFORMED_FUNCTION_CALL"), generate_stream({"text": "a"})[:1], []):
        with pytest.raises(StreamBroken):
            _heard(events)


def test_a_question_that_is_not_let_through_is_refused() -> None:
    blocked = {"promptFeedback": {"blockReason": "SAFETY"}, "usageMetadata": {"promptTokenCount": 5}}
    reply = collect(CODEC.read_reply(blocked))
    assert reply.parts == () and reply.finish.reason == "refusal" and reply.finish.usage


def test_an_answer_has_its_form() -> None:
    count = TokenCount.of(input=60, cache_read=40, output=20, reasoning=5)
    reply = Reply("r1", "real", (Thinking("hm"), Text("Hi")), Finished("length", tokens=count))
    body = CODEC.write_reply(reply, _read())
    assert body == {
        "responseId": "r1",
        "modelVersion": "real",
        "candidates": [
            {
                "index": 0,
                "finishReason": "MAX_TOKENS",
                "content": {"role": "model", "parts": [{"text": "Hi"}, body_seal(body)]},
            }
        ],
        "usageMetadata": GENERATE_USAGE,
    }
    unknown = CODEC.write_reply(Reply("r1", "real", (), Finished("end")), _read())
    assert "usageMetadata" not in unknown and unknown["candidates"][0]["content"]["parts"] == [{"text": ""}]


def body_seal(body: dict[str, Any]) -> dict[str, Any]:
    last = body["candidates"][0]["content"]["parts"][-1]
    assert last["text"] == "" and base64.b64decode(last["thoughtSignature"], validate=True)
    return last


def test_errors_have_its_form() -> None:
    error = CODEC.write_error(429, "Slow down", "gateway_too_often")["error"]
    assert (error["code"], error["status"], error["message"]) == (429, "RESOURCE_EXHAUSTED", "Slow down")
    assert error["details"][0]["reason"] == "GATEWAY_TOO_OFTEN"
    (told,) = read_stream(CODEC.writer(_read()).fail("broke", "upstream_error"))
    assert told[0] == "" and told[1]["error"]["status"] == "UNAVAILABLE"


# ------------------------------------------------------------------ reasoning


THOUGHT = {"type": "thinking", "thinking": "先想一想", "signature": "SIG=="}
CALL = {"type": "tool_use", "id": "toolu_1", "name": "read_file", "input": {"path": "c.py"}}


def _parts(raw: bytes) -> list[dict[str, Any]]:
    assert all(name == "" for name, _ in read_stream(raw)), "its events have no names"
    found = [data["candidates"][0]["content"]["parts"] for _, data in read_stream(raw)]
    return [part for parts in found for part in parts]


def test_thoughts_are_shown_only_to_who_asks_for_them() -> None:
    for wanted in (True, False):
        config = {"thinkingConfig": {"thinkingLevel": "HIGH", "includeThoughts": wanted}}
        script = Script(messages_stream(THOUGHT, {"type": "text", "text": "Hi"}))
        _, _, raw = _exchange("generate", "messages", script, generationConfig=config)
        shown = "".join(part["text"] for part in _parts(raw) if part.get("thought"))
        assert shown == ("先想一想" if wanted else ""), "some clients take it for the answer"


def test_reasoning_comes_back_with_the_call_although_the_client_drops_it() -> None:
    """Gemini CLI forgets thoughts and empty texts; the seal on the call it returns."""
    script = Script(messages_stream(THOUGHT, {"type": "text", "text": "I look."}, CALL, stop="tool_use"))
    _, _, raw = _exchange("generate", "messages", script)
    kept = [part for part in _parts(raw) if not part.get("thought") and part.get("text") != ""]
    (called,) = [part for part in kept if "functionCall" in part]
    assert base64.b64decode(called["thoughtSignature"], validate=True), "some clients decode it"
    result = {"functionResponse": {"id": "toolu_1", "name": "read_file", "response": {"output": "1"}}}
    contents = [
        {"role": "user", "parts": [{"text": "x"}]},
        {"role": "model", "parts": kept},
        {"role": "user", "parts": [result]},
    ]
    service, _, _ = _exchange(
        "generate", "messages", Script(messages_stream({"type": "text", "text": "done"})), contents=contents
    )
    said = service.bodies[0]["messages"][1]["content"]
    assert said[0] == THOUGHT and said[-1]["type"] == "tool_use"

    # The service of another protocol, and Google itself, do not see a seal that is not theirs.
    service, _, _ = _exchange(
        "generate", "generate", Script(generate_stream({"text": "x"})), contents=contents
    )
    assert "thoughtSignature" not in json.dumps(service.bodies[0])
    assert contents[1]["parts"][-1]["thoughtSignature"], "the client's own request is left alone"


def test_every_call_keeps_the_reasoning_before_it() -> None:
    second = {"type": "thinking", "thinking": "weiter", "signature": "SIG2"}
    script = Script(messages_stream(THOUGHT, CALL, second, CALL | {"id": "toolu_2"}, stop="tool_use"))
    _, _, raw = _exchange("generate", "messages", script)
    calls = [part for part in _parts(raw) if "functionCall" in part]
    (message,) = CODEC.read_request({"model": "m", "contents": [{"role": "model", "parts": calls}]}).messages
    kinds = [(type(part).__name__, getattr(part, "signature", "")) for part in message.parts]
    assert kinds == [("Thinking", "SIG=="), ("ToolCall", ""), ("Thinking", "SIG2"), ("ToolCall", "")]


def test_a_signature_of_its_own_travels_through_another_client() -> None:
    """Claude Code with a Google key: what Gemini hung on its call comes back on the same call."""
    call = {
        "functionCall": {"id": "g1", "name": "read_file", "args": {"path": "c.py"}},
        "thoughtSignature": "GOOG",
    }
    _, _, raw = _exchange("messages", "generate", Script(generate_stream({"text": "I look."}, call)))
    reader, decoder = CODECS["messages"].reader(), Decoder()
    reply = collect([*(e for s in decoder.feed(raw) for e in reader.feed(s)), *reader.finish()])
    said = CODECS["messages"].write_reply(reply, _read())["content"]
    history = [
        {"role": "user", "content": "x"},
        {"role": "assistant", "content": said},
        {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "g1", "content": "1"}]},
    ]
    script = Script(generate_stream({"text": "done"}))
    service, _, _ = _exchange("messages", "generate", script, messages=history)
    assert service.bodies[0]["contents"][1]["parts"] == [{"text": "I look."}, call]


def test_a_seal_that_was_damaged_is_forgotten() -> None:
    from thingprism.integrations.llm.generate import _MARK

    for broken in (_MARK + "x", _MARK + "%%%", _MARK):
        part = {"text": "Hi", "thoughtSignature": broken}
        request = CODEC.read_request({"model": "m", "contents": [{"role": "model", "parts": [part]}]})
        assert request.messages[0].parts == (Text("Hi"),)
