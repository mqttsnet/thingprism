"""Whole conversations of the programs people really connect, across protocols.

Each client sends what it sends in life: its own headers and fields, and on every next turn everything
that was said before, in the form in which the gateway gave it out. The accounts behind it speak
another protocol, so a turn only works if nothing was lost on the way there and back.
"""

import json
from typing import Any

import httpx2
from fastapi.testclient import TestClient

from .llm_fakes import CHAT_USAGE, Script, chat_stream, messages_stream, read_stream
from .test_gateway import DEEPSEEK, OPENAI, Desk, desk, vendors

__all__ = ["desk", "vendors"]

GOOGLE, ANTHROPIC = "generativelanguage.googleapis.com", "api.anthropic.com"
SHELL = {"type": "object", "properties": {"command": {"type": "string"}}, "required": ["command"]}


def _model(desk: Desk, provider: str, model: str) -> str:
    """An account of the provider, a list with this one model, and an application's key."""
    desk.hub.account(provider.title(), provider=provider)
    with desk.hub.session() as session:
        from thingprism.integrations.llm import Model
        from thingprism.modules.accounts import service as accounts
        from thingprism.modules.accounts.models import Account
        from thingprism.modules.gateway import catalog

        row = session.query(Account).filter_by(provider=provider).one()
        accounts.keep_key(desk.hub.app.state.secret_box, row, f"sk-canary-{provider}-0001")
        catalog.store_list(session, desk.hub.ws, row.id, [Model(model, model)])
    return desk.app()["key"]


def _call(name: str, arguments: dict[str, Any], id: str = "call_1") -> dict[str, Any]:
    function = {"name": name, "arguments": json.dumps(arguments)}
    return {"tool_calls": [{"index": 0, "id": id, "type": "function", "function": function}]}


def _sent(desk: Desk, turn: int = -1) -> dict[str, Any]:
    return json.loads(desk.vendors.asked[turn][1].content)


# ------------------------------------------------------------------ Codex: Responses, streamed


class Codex:
    def __init__(self, desk: Desk, key: str, model: str) -> None:
        self.http = TestClient(desk.hub.app)
        self.model = model
        self.key = key
        self.said: list[dict[str, Any]] = []

    def turn(self, *new: dict[str, Any]) -> list[dict[str, Any]]:
        """Codex keeps the history itself and sends all of it (``store: false``)."""
        self.said += new
        body = {
            "model": self.model,
            "instructions": "You are Codex.",
            "input": self.said,
            "tools": [
                {"type": "function", "name": "shell", "strict": False, "parameters": SHELL},
                {"type": "web_search"},
            ],
            "tool_choice": "auto",
            "parallel_tool_calls": True,
            "reasoning": {"effort": "medium", "summary": "auto"},
            "store": False,
            "stream": True,
            "include": ["reasoning.encrypted_content"],
            "prompt_cache_key": "01-session",
        }
        headers = {
            "authorization": f"Bearer {self.key}",
            "originator": "codex_cli_rs",
            "session_id": "01-session",
            "openai-beta": "responses=experimental",
            "accept": "text/event-stream",
        }
        answer = self.http.post("/v1/responses", json=body, headers=headers)
        assert answer.status_code == 200, answer.text
        events = read_stream(answer.content)
        assert events[0][0] == "response.created" and events[-1][0] == "response.completed"
        output = [data["item"] for name, data in events if name == "response.output_item.done"]
        assert events[-1][1]["response"]["usage"]["total_tokens"] == 120
        self.said += output
        return output


def test_codex_works_with_an_account_that_only_chats(desk: Desk) -> None:
    key = _model(desk, "google", "gemini-3-pro")
    codex = Codex(desk, key, "gemini-3-pro")
    signed = _call("shell", {"command": "ls"})
    signed["tool_calls"][0]["extra_content"] = {"google": {"thought_signature": "SEAL"}}
    desk.vendors.script(GOOGLE, Script(chat_stream({"content": "Let me look."}, signed, usage=CHAT_USAGE)))
    first = codex.turn({"role": "user", "content": [{"type": "input_text", "text": "list the files"}]})
    call = next(item for item in first if item["type"] == "function_call")
    assert json.loads(call["arguments"]) == {"command": "ls"}

    desk.vendors.script(GOOGLE, Script(chat_stream({"content": "Two files."}, usage=CHAT_USAGE)))
    second = codex.turn({"type": "function_call_output", "call_id": call["call_id"], "output": "a\nb"})
    assert second[-1]["content"][0]["text"] == "Two files."
    # The account got the whole conversation in its own form, its seal included.
    messages = _sent(desk)["messages"]
    assert [m["role"] for m in messages] == ["system", "user", "assistant", "tool"]
    assert messages[2]["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "SEAL"
    assert (
        messages[3]["content"] == "a\nb" and messages[3]["tool_call_id"] == messages[2]["tool_calls"][0]["id"]
    )
    assert [tool["function"]["name"] for tool in _sent(desk)["tools"]] == ["shell"]
    assert _sent(desk)["reasoning_effort"] == "medium"


def test_a_vendors_seal_does_not_reach_another_vendor(desk: Desk) -> None:
    """Services that check their fields would refuse the whole request."""
    key = _model(desk, "google", "shared-model")
    _model(desk, "mistral", "shared-model")
    codex = Codex(desk, key, "shared-model")
    signed = _call("shell", {"command": "ls"})
    signed["tool_calls"][0]["extra_content"] = {"google": {"thought_signature": "SEAL"}}
    desk.vendors.script(GOOGLE, Script(chat_stream(signed, usage=CHAT_USAGE)))
    codex.turn({"role": "user", "content": [{"type": "input_text", "text": "list"}]})
    desk.vendors.script(GOOGLE, Script(body={"error": {"message": "busy"}}, status=503))
    codex.turn({"type": "function_call_output", "call_id": "call_1", "output": "a"})
    assert desk.vendors.hosts == [GOOGLE, GOOGLE, "api.mistral.ai"]
    assert "SEAL" in str(_sent(desk, 1)) and "SEAL" not in str(_sent(desk))
    assert "extra_content" not in str(_sent(desk)) and "tp-seal" not in str(_sent(desk))


def test_codex_goes_on_with_claude(desk: Desk) -> None:
    key = _model(desk, "anthropic", "claude-opus-5-6")
    codex = Codex(desk, key, "claude-opus-5-6")
    thinking = {"type": "thinking", "thinking": "hm", "signature": "SIGNED"}
    use = {"type": "tool_use", "id": "toolu_1", "name": "shell", "input": {"command": "ls"}}
    desk.vendors.script(ANTHROPIC, Script(messages_stream(thinking, use, stop="tool_use")))
    first = codex.turn({"role": "user", "content": [{"type": "input_text", "text": "list"}]})
    call = next(item for item in first if item["type"] == "function_call")
    desk.vendors.script(ANTHROPIC, Script(messages_stream({"type": "text", "text": "Done."})))
    codex.turn({"type": "function_call_output", "call_id": call["call_id"], "output": "a"})
    said = _sent(desk)["messages"][1]["content"]
    # Its signed thinking comes back exactly as it was, or the next request would be refused.
    assert said[0] == thinking and said[1] | {"id": use["id"]} == use
    assert _sent(desk)["messages"][2]["content"][0]["tool_use_id"] == said[1]["id"]


# ------------------------------------------------------------------ Claude Code: Messages


def _claude(
    desk: Desk, key: str, body: dict[str, Any], path: str = "/v1/messages?beta=true"
) -> httpx2.Response:
    headers = {
        "authorization": f"Bearer {key}",
        "anthropic-version": "2023-06-01",
        "anthropic-beta": "claude-code-20250219,interleaved-thinking-2025-05-14",
        "x-app": "cli",
    }
    return TestClient(desk.hub.app).post(path, json=body, headers=headers)


def test_claude_code_works_with_an_openai_key(desk: Desk) -> None:
    from .llm_fakes import RESPONSES_USAGE, responses_stream

    key = _model(desk, "openai", "gpt-5.5")
    desk.hub.call("POST", "/gateway/aliases", status=201, json={"name": "claude-*", "alias_of": "gpt-5.5"})
    ask = {
        "model": "claude-sonnet-5-6",
        "max_tokens": 32000,
        "system": [{"type": "text", "text": "You are Claude Code.", "cache_control": {"type": "ephemeral"}}],
        "tools": [{"name": "Bash", "description": "Runs", "input_schema": SHELL}],
        "thinking": {"type": "adaptive"},
        "metadata": {"user_id": "u"},
        "stream": True,
    }
    history: list[dict[str, Any]] = [{"role": "user", "content": "list the files"}]
    reasoning = {"type": "reasoning", "id": "rs_1", "summary": [], "encrypted_content": "OPAQUE"}
    call = {
        "type": "function_call", "id": "fc_1", "call_id": "call_1", "name": "Bash",
        "arguments": '{"command":"ls"}',
    }  # fmt: skip
    desk.vendors.script(OPENAI, Script(responses_stream(reasoning, call, usage=RESPONSES_USAGE)))
    events = read_stream(_claude(desk, key, ask | {"messages": history}).content)
    assert events[0][1]["message"]["model"] == "gpt-x"  # which model really answered is no secret
    blocks: dict[int, dict[str, Any]] = {}
    for name, data in events:
        if name == "content_block_start":
            blocks[data["index"]] = dict(data["content_block"]) | {"raw": ""}
        elif name == "content_block_delta":
            delta = data["delta"]
            block = blocks[data["index"]]
            block["raw"] += delta.get("partial_json", "")
            if delta["type"] == "signature_delta":
                block["signature"] = delta["signature"]
            if delta["type"] == "thinking_delta":
                block["thinking"] += delta["thinking"]
    said = []
    for block in blocks.values():
        raw = block.pop("raw")
        said.append(block | ({"input": json.loads(raw)} if block["type"] == "tool_use" else {}))
    use = next(block for block in said if block["type"] == "tool_use")
    assert use["input"] == {"command": "ls"}
    assert events[-2][1]["delta"]["stop_reason"] == "tool_use"

    result = {"type": "tool_result", "tool_use_id": use["id"], "content": [{"type": "text", "text": "a"}]}
    history += [{"role": "assistant", "content": said}, {"role": "user", "content": [result]}]
    message = {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "One."}]}
    desk.vendors.script(OPENAI, Script(responses_stream(message, usage=RESPONSES_USAGE)))
    events = read_stream(_claude(desk, key, ask | {"messages": history}).content)
    pieces = [data["delta"].get("text", "") for name, data in events if name == "content_block_delta"]
    assert "".join(pieces) == "One."
    kinds = [item.get("type", "message") for item in _sent(desk)["input"]]
    assert kinds == ["message", "reasoning", "function_call", "function_call_output"]
    assert _sent(desk)["input"][1]["encrypted_content"] == "OPAQUE" and _sent(desk)["store"] is False


def test_what_claude_code_asks_besides(desk: Desk) -> None:
    key = _model(desk, "deepseek", "deepseek-flash")
    listed = TestClient(desk.hub.app).get(
        "/v1/models?limit=1000", headers={"x-api-key": key, "anthropic-version": "2023-06-01"}
    )
    assert listed.json()["data"][0]["display_name"] == "deepseek-flash" and listed.json()["has_more"] is False
    # There is no counting of tokens; Claude Code then estimates. It must not look like a web page.
    counted = _claude(desk, key, {"model": "x", "messages": []}, "/v1/messages/count_tokens")
    assert counted.status_code in (404, 405) and "json" in counted.headers["content-type"]
    assert desk.vendors.hosts == []


# ------------------------------------------------------------------ Cherry Studio: Chat Completions


def test_cherry_studio_lists_checks_and_chats(desk: Desk) -> None:
    key = _model(desk, "anthropic", "claude-opus-5-6")
    http = TestClient(
        desk.hub.app, headers={"authorization": f"Bearer {key}", "origin": "http://localhost:5173"}
    )
    models = http.get("/v1/models").json()
    assert [(m["id"], m["object"]) for m in models["data"]] == [("claude-opus-5-6", "model")]

    # The check of a connection is one short question without a stream.
    text = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6"}
    text |= {"content": [{"type": "text", "text": "hi"}], "stop_reason": "end_turn"}  # type: ignore[dict-item]
    text |= {"usage": {"input_tokens": 3, "output_tokens": 1}}  # type: ignore[dict-item]
    desk.vendors.script(ANTHROPIC, Script(body=text))
    check = {"model": "claude-opus-5-6", "messages": [{"role": "user", "content": "hi"}], "stream": False}
    found = http.post("/v1/chat/completions", json=check).json()
    assert found["choices"][0]["message"]["content"] == "hi" and found["usage"]["total_tokens"] == 4

    picture = "data:image/png;base64,iVBORw0KGgo="
    question = [
        {"type": "text", "text": "what is this?"},
        {"type": "image_url", "image_url": {"url": picture}},
    ]
    body = {
        "model": "claude-opus-5-6",
        "messages": [{"role": "system", "content": "Be short."}, {"role": "user", "content": question}],
        "temperature": 0.7,
        "top_p": 1,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    answer = [
        {"type": "thinking", "thinking": "a cat?", "signature": "S"},
        {"type": "text", "text": "A cat."},
    ]
    desk.vendors.script(ANTHROPIC, Script(messages_stream(*answer)))
    chunks = [data for _, data in read_stream(http.post("/v1/chat/completions", json=body).content)]
    assert chunks[-1] == "[DONE]" and chunks[-2]["usage"]["completion_tokens"] == 20
    deltas = [chunk["choices"][0]["delta"] for chunk in chunks[:-1] if chunk.get("choices")]
    assert "".join(d.get("content") or "" for d in deltas) == "A cat."
    assert "".join(d.get("reasoning_content") or "" for d in deltas) == "a cat?"
    sent = _sent(desk)
    assert sent["system"] and "temperature" not in sent and "top_p" not in sent  # this model refuses them
    source = next(b for b in sent["messages"][0]["content"] if b["type"] == "image")["source"]
    assert source == {"type": "base64", "media_type": "image/png", "data": "iVBORw0KGgo="}


def test_a_conversation_moves_to_another_vendor_in_the_middle(desk: Desk) -> None:
    """The first account runs dry; the second one, of another vendor and protocol, goes on."""
    key = _model(desk, "deepseek", "shared-model")
    _model(desk, "anthropic", "shared-model")
    codex = Codex(desk, key, "shared-model")
    call = {
        "type": "function_call", "id": "fc_1", "call_id": "call_1", "name": "shell",
        "arguments": '{"command":"ls"}',
    }  # fmt: skip
    from .llm_fakes import RESPONSES_USAGE, responses_stream

    desk.vendors.script(DEEPSEEK, Script(responses_stream(call, usage=RESPONSES_USAGE)))
    codex.turn({"role": "user", "content": [{"type": "input_text", "text": "list"}]})
    desk.vendors.script(DEEPSEEK, Script(body={"error": {"message": "Insufficient Balance"}}, status=402))
    desk.vendors.script(ANTHROPIC, Script(messages_stream({"type": "text", "text": "One file."})))
    said = codex.turn({"type": "function_call_output", "call_id": "call_1", "output": "a"})
    assert said[-1]["content"][0]["text"] == "One file."
    assert desk.vendors.hosts == [DEEPSEEK, DEEPSEEK, ANTHROPIC]
    blocks = [[block["type"] for block in message["content"]] for message in _sent(desk)["messages"]]
    assert blocks == [["text"], ["tool_use"], ["tool_result"]]
