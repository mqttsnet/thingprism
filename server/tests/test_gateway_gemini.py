"""Programs made for Gemini at the gateway: every key answers them, theirs stays secret wherever they put
it, and only a service that counts is asked to count."""

import logging
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from thingprism.core.db import Base
from thingprism.core.requestlog import shown
from thingprism.modules.gateway.models import GatewayRequest
from thingprism.modules.logs.models import LogEventRow
from thingprism.modules.usage.models import UsageRecord

from .llm_fakes import CHAT_USAGE, Script, chat_stream, generate_stream, messages_stream, read_stream
from .test_gateway import DEEPSEEK, Desk, desk, vendors
from .test_gateway_clients import ANTHROPIC, GOOGLE, SHELL, _model, _sent

__all__ = ["desk", "vendors"]

ASK = {"contents": [{"role": "user", "parts": [{"text": "geheime frage"}]}]}


def _post(
    desk: Desk, model: str, key: str = "", body: Any = None, *, method: str = "generateContent", **more: Any
) -> httpx2.Response:
    headers = {"x-goog-api-key": key} if key else {}
    params = more.pop("params", None)
    url = f"/v1beta/models/{model}:{method}"
    return TestClient(desk.hub.app, follow_redirects=False).post(
        url, json=ASK if body is None else body, headers=headers | more, params=params
    )


def _said(answer: httpx2.Response) -> str:
    parts = answer.json()["candidates"][0]["content"]["parts"]
    return "".join(part.get("text", "") for part in parts)


def test_a_key_of_another_vendor_answers(desk: Desk) -> None:
    key = _model(desk, "deepseek", "deepseek-flash")
    answer = _post(desk, "deepseek-flash", key)
    assert answer.status_code == 200 and _said(answer) == f"by {DEEPSEEK}"
    assert answer.json()["usageMetadata"]["totalTokenCount"] == 120
    assert _sent(desk)["messages"] == [{"role": "user", "content": "geheime frage"}]

    streamed = _post(desk, "deepseek-flash", key, method="streamGenerateContent", params={"alt": "sse"})
    assert streamed.headers["content-type"].startswith("text/event-stream")
    events = [data for _, data in read_stream(streamed.content)]
    assert events[-1]["candidates"][0]["finishReason"] == "STOP" and events[-1]["usageMetadata"]
    # Without the word for events it is a list, as at Google.
    listed = _post(desk, "deepseek-flash", key, method="streamGenerateContent")
    assert [one["candidates"][0]["finishReason"] for one in listed.json()] == ["STOP"]
    assert [row["status"] for row in desk.requests()] == [200, 200, 200]


@pytest.mark.parametrize("place", ["address", "header", "bearer"])
def test_the_key_is_seen_by_nobody(desk: Desk, caplog: pytest.LogCaptureFixture, place: str) -> None:
    """In the address it would stand in every log on the way. Only the gateway itself reads it."""
    caplog.set_level(logging.DEBUG)
    key = _model(desk, "google", "gemini-3-pro")
    desk.vendors.script(GOOGLE, Script(body={"error": {"message": "overloaded"}}, status=503))
    if place == "address":
        answer = _post(desk, "gemini-3-pro", params={"key": key, "alt": "json"})
        seen = TestClient(desk.hub.app).get("/v1beta/models", params={"key": key})
    else:
        given = {"x-goog-api-key": key} if place == "header" else {"authorization": f"Bearer {key}"}
        answer = _post(desk, "gemini-3-pro", **given)
        seen = TestClient(desk.hub.app).get("/v1beta/models", headers=given)
    assert answer.status_code == 502 and seen.status_code == 200
    assert answer.json()["error"]["status"] == "UNAVAILABLE"
    for one in (answer, seen):
        assert one.headers["referrer-policy"] == "no-referrer" and one.headers["cache-control"] == "no-store"
        assert key not in one.text and key not in str(one.headers)
    ((_, request),) = desk.vendors.asked
    assert key not in str(request.url) + str(request.headers) and "canary" not in str(request.url)
    assert request.headers["x-goog-api-key"] == "sk-canary-google-0001"

    desk.hub.app.state.log_keeper.flush()
    with desk.hub.session() as session:
        assert session.scalars(select(LogEventRow)).all() and session.scalars(select(GatewayRequest)).all()
        for table in Base.metadata.sorted_tables:
            assert key not in str(session.execute(select(table)).all()), table.name
    # What the client of this test itself wrote down is not ours.
    ours = [r.getMessage() for r in caplog.records if not r.name.startswith("httpx2")]
    assert not any(key in line for line in ours)


def test_the_log_of_requests_has_no_key() -> None:
    line = shown("/v1beta/models/gemini-3-pro:generateContent?key=tpg_canary&alt=sse")
    assert "tpg_canary" not in line and line.endswith("?…")


def test_who_may_not_is_told_in_googles_words(desk: Desk) -> None:
    key = _model(desk, "deepseek", "deepseek-flash")
    for answer, status, word in (
        (_post(desk, "deepseek-flash"), 401, "UNAUTHENTICATED"),
        (_post(desk, "deepseek-flash", "tpg_wrong"), 401, "UNAUTHENTICATED"),
        (_post(desk, "nobody-has-it", key), 404, "NOT_FOUND"),
        (_post(desk, "deepseek-flash", key, {"contents": []}), 400, "INVALID_ARGUMENT"),
        (_post(desk, "deepseek-flash", key, [1]), 400, "INVALID_ARGUMENT"),
        (_post(desk, "deepseek-flash", key, method="embedContent"), 404, "NOT_FOUND"),
    ):
        error = answer.json()["error"]
        assert (answer.status_code, error["code"], error["status"]) == (status, status, word), error
    assert desk.vendors.hosts == []


def test_models_are_listed_in_its_form(desk: Desk) -> None:
    key = _model(desk, "deepseek", "deepseek-flash")
    http = TestClient(desk.hub.app, headers={"x-goog-api-key": key})
    model = {
        "name": "models/deepseek-flash",
        "displayName": "deepseek-flash",
        "supportedGenerationMethods": ["generateContent"],
    }
    assert http.get("/v1beta/models?pageSize=50").json() == {"models": [model]}
    assert http.get("/v1beta/models/deepseek-flash").json() == model
    assert http.get("/v1beta/models/other").status_code == 404


def test_only_who_counts_is_asked_to(desk: Desk) -> None:
    key = _model(desk, "google", "gemini-3-pro")
    desk.vendors.script(GOOGLE, Script(body={"totalTokens": 7}))
    counted = _post(desk, "gemini-3-pro", key, method="countTokens")
    assert counted.status_code == 200 and counted.json() == {"totalTokens": 7}
    assert str(desk.vendors.asked[-1][1].url).endswith("/v1beta/models/gemini-3-pro:countTokens")
    with desk.hub.session() as session:
        assert session.scalars(select(UsageRecord)).all() == [], "nothing was used"
    (row,) = desk.requests()
    assert row["status"] == 200 and row["tokens"] is None


def test_nothing_is_estimated(desk: Desk) -> None:
    """Another vendor's key: it is said that nobody counts, and nobody is asked."""
    key = _model(desk, "deepseek", "deepseek-flash")
    desk.hub.call(
        "POST", "/gateway/aliases", status=201, json={"name": "gemini-*", "alias_of": "deepseek-flash"}
    )
    refused = _post(desk, "gemini-3-pro", key, method="countTokens")
    assert refused.status_code == 501 and refused.json()["error"]["status"] == "UNIMPLEMENTED"
    assert desk.vendors.hosts == []
    assert _post(desk, "gemini-3-pro", key).status_code == 200, "but it answers"


class GeminiCLI:
    """It keeps the history itself, forgets thoughts and empty texts, and puts the name of the tool in front
    of every id (packages/core/src/core/geminiChat.ts)."""

    def __init__(self, desk: Desk, key: str, model: str) -> None:
        self.desk, self.key, self.model = desk, key, model
        self.said: list[dict[str, Any]] = []

    def turn(self, *parts: dict[str, Any]) -> list[dict[str, Any]]:
        self.said.append({"role": "user", "parts": list(parts)})
        body = {
            "contents": self.said,
            "systemInstruction": {"role": "user", "parts": [{"text": "You are Gemini CLI."}]},
            "tools": [
                {"functionDeclarations": [{"name": "run_shell_command", "parametersJsonSchema": SHELL}]}
            ],
            "generationConfig": {
                "temperature": 1,
                "topP": 0.95,
                "topK": 64,
                "thinkingConfig": {"includeThoughts": True, "thinkingLevel": "HIGH"},
            },
        }
        answer = _post(
            self.desk,
            self.model,
            self.key,
            body,
            method="streamGenerateContent",
            params={"alt": "sse"},
            **{"user-agent": "GeminiCLI/0.40.0", "x-gemini-api-privileged-user-id": "someone"},
        )
        assert answer.status_code == 200, answer.text
        events = [data for _, data in read_stream(answer.content)]
        assert events[-1]["candidates"][0]["finishReason"], "without it the program asks again"
        found = [part for data in events for part in data["candidates"][0]["content"]["parts"]]
        kept = [part for part in found if not part.get("thought") and part.get("text") != ""]
        for part in kept:
            if call := part.get("functionCall"):
                call["id"] = f"{call['name']}__{call['id']}"
        self.said.append({"role": "model", "parts": kept})
        return kept


def test_gemini_cli_goes_through_a_conversation_with_claude(desk: Desk) -> None:
    key = _model(desk, "anthropic", "claude-opus-5-6")
    desk.hub.call(
        "POST", "/gateway/aliases", status=201, json={"name": "gemini-*", "alias_of": "claude-opus-5-6"}
    )
    cli = GeminiCLI(desk, key, "gemini-3-pro-preview")
    thought = {"type": "thinking", "thinking": "Erst schauen", "signature": "SIG=="}
    use = {"type": "tool_use", "id": "toolu_1", "name": "run_shell_command", "input": {"command": "ls"}}
    desk.vendors.script(ANTHROPIC, Script(messages_stream(thought, use, stop="tool_use")))
    (call,) = cli.turn({"text": "list the files"})
    assert call["functionCall"]["args"] == {"command": "ls"}

    desk.vendors.script(ANTHROPIC, Script(messages_stream({"type": "text", "text": "One."})))
    result = {"id": call["functionCall"]["id"], "name": "run_shell_command", "response": {"output": "a.py"}}
    assert "".join(part["text"] for part in cli.turn({"functionResponse": result})) == "One."
    first, second, third = _sent(desk)["messages"]
    assert second["content"][0] == thought, "Claude has its own reasoning back"
    assert second["content"][1]["id"] == third["content"][0]["tool_use_id"]
    assert (
        first["role"] == third["role"] == "user" and _sent(desk)["system"][0]["text"] == "You are Gemini CLI."
    )


def test_a_conversation_goes_on_with_google_and_comes_back(desk: Desk) -> None:
    """Through the same program: a seal of one vendor is never shown to the other."""
    chatting = _model(desk, "deepseek", "deepseek-flash")
    key = _model(desk, "google", "gemini-3-pro")
    del chatting
    cli = GeminiCLI(desk, key, "deepseek-flash")
    function = {"name": "run_shell_command", "arguments": '{"command":"ls"}'}
    pieces = [
        {"reasoning_content": "mal sehen"},
        {"tool_calls": [{"index": 0, "id": "c1", "function": function}]},
    ]
    desk.vendors.script(DEEPSEEK, Script(chat_stream(*pieces, finish="tool_calls", usage=CHAT_USAGE)))
    (call,) = cli.turn({"text": "list the files"})
    assert call["thoughtSignature"]

    cli.model = "gemini-3-pro"
    desk.vendors.script(GOOGLE, Script(generate_stream({"text": "One."})))
    result = {"id": call["functionCall"]["id"], "name": "run_shell_command", "response": {"output": "a.py"}}
    cli.turn({"functionResponse": result})
    sent = _sent(desk)["contents"][1]["parts"]
    assert sent[0]["thoughtSignature"] == "skip_thought_signature_validator"
    assert "generationConfig" in _sent(desk) and _sent(desk)["generationConfig"]["topK"] == 64

    cli.model = "deepseek-flash"
    cli.turn({"text": "thanks"})
    called = _sent(desk)["messages"][2]
    assert called["reasoning_content"] == "mal sehen" and len(called["tool_calls"]) == 1
