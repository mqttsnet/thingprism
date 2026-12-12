import threading
import time
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text

from thingprism.core.crypto import SecretBox

from .conftest import add_member, login_as
from .fakes import FakeModel, FakeWeb, Reply, outbound
from .test_content import Editor, doc, para


@pytest.fixture
def model(app: FastAPI) -> Iterator[FakeModel]:
    fake = FakeModel()
    previous = app.state.outbound
    app.state.outbound = outbound(fake, FakeWeb())
    yield fake
    app.state.outbound = previous


def _ai(workspace_id: str) -> str:
    return f"/api/workspaces/{workspace_id}/ai"


def _provider(client: TestClient, workspace_id: str, **overrides: Any) -> dict[str, Any]:
    body = {
        "name": "测试模型",
        "base_url": "https://model.test/v1",
        "model": "demo",
        "api_key": "sk-test-0001",
    }
    response = client.post(f"{_ai(workspace_id)}/providers", json={**body, **overrides})
    assert response.status_code == 201, response.text
    return response.json()


def _conversation(client: TestClient, workspace_id: str, work_id: str | None = None) -> str:
    response = client.post(f"{_ai(workspace_id)}/conversations", json={"work_id": work_id})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _send(client: TestClient, workspace_id: str, conversation_id: str, **body: Any) -> Any:
    body.setdefault("request_id", str(uuid.uuid4()))
    return client.post(f"{_ai(workspace_id)}/conversations/{conversation_id}/messages", json=body)


def _wait(client: TestClient, workspace_id: str, message_id: str, timeout: float = 5) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    while True:
        message = client.get(f"{_ai(workspace_id)}/messages/{message_id}").json()
        if message["status"] != "running" or time.monotonic() > deadline:
            return message
        time.sleep(0.02)


def _until(condition: Any, timeout: float = 5) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "condition not met in time"
        time.sleep(0.01)


# ---------------------------------------------------------------- providers


def test_providers_are_managed_by_admins_with_sealed_keys(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    ai = _ai(workspace_id)
    status = client.get(f"{ai}/status").json()
    assert (status["available"], status["reason"]) == (False, "not_configured")
    assert "手动编辑不受影响" in status["message"]

    first = _provider(client, workspace_id)
    assert (first["is_default"], first["key_hint"], first["key_status"]) == (True, "…0001", "ok")
    assert "api_key" not in first
    second = _provider(client, workspace_id, name="本地模型", base_url="http://ollama:11434/v1", api_key=None)
    assert (second["is_default"], second["key_status"]) == (False, "none")
    with app.state.engine.connect() as conn:
        sealed = conn.execute(
            text("SELECT api_key_sealed FROM ai_providers WHERE api_key_sealed IS NOT NULL")
        ).all()
    assert len(sealed) == 1 and "sk-test" not in sealed[0][0]

    assert (
        client.post(
            f"{ai}/providers", json={"name": "测试模型", "base_url": "https://x.example/v1", "model": "m"}
        ).status_code
        == 409
    )
    bad = client.post(
        f"{ai}/providers", json={"name": "x", "base_url": "http://api.example.com/v1", "model": "m"}
    )
    assert bad.json()["error"]["code"] == "invalid_base_url"

    updated = client.patch(f"{ai}/providers/{second['id']}", json={"is_default": True}).json()
    assert updated["is_default"] is True
    providers = client.get(f"{ai}/providers").json()
    assert [p["is_default"] for p in providers] == [False, True]
    assert client.get(f"{ai}/status").json()["provider_name"] == "本地模型"

    assert client.delete(f"{ai}/providers/{second['id']}").status_code == 204
    assert client.get(f"{ai}/providers").json()[0]["is_default"] is True  # the default moves on

    add_member(app, workspace_id, "editor@example.com", "editor")
    login_as(client, "editor@example.com")
    assert client.get(f"{ai}/providers").status_code == 403
    assert client.get(f"{ai}/status").json()["available"] is True


def test_providers_speak_either_protocol_and_offer_several_models(
    client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    ai = _ai(workspace_id)
    # The form asks the service for its models with the key typed in, before saving.
    listed = client.post(
        f"{ai}/models",
        json={"protocol": "anthropic", "base_url": "https://model.test/v1", "api_key": "sk-test-0002"},
    )
    assert listed.status_code == 200, listed.text
    assert listed.json() == {"models": ["demo-model", "writer-large", "writer-mini"]}
    assert model.paths[-1] == "GET /v1/models"

    provider = _provider(
        client,
        workspace_id,
        name="ThingRoute",
        protocol="anthropic",
        base_url="https://model.test/v1/messages",
        model="writer-large",
        models=["writer-mini", "writer-large", "writer-mini"],
        api_key="sk-test-0002",
    )
    assert provider["protocol"] == "anthropic"
    assert provider["base_url"] == "https://model.test"
    assert provider["models"] == ["writer-large", "writer-mini"]

    # Later, the saved key is used when none is typed; a wrong key is reported.
    again = client.post(
        f"{ai}/models",
        json={"protocol": "anthropic", "base_url": "https://model.test", "provider_id": provider["id"]},
    )
    assert again.json()["models"] == ["demo-model", "writer-large", "writer-mini"]
    assert model.paths[-1] == "GET /v1/models"
    wrong = client.post(
        f"{ai}/models", json={"base_url": "https://model.test/v1", "api_key": "sk-wrong-0000"}
    )
    assert wrong.status_code == 502
    assert wrong.json()["error"]["code"] == "model_auth"

    second = _provider(client, workspace_id, name="本地", model="local-a")
    status = client.get(f"{ai}/status").json()
    assert [(c["provider_name"], c["model"], c["is_default"]) for c in status["choices"]] == [
        ("ThingRoute", "writer-large", True),
        ("ThingRoute", "writer-mini", False),
        ("本地", "local-a", False),
    ]

    # A member picks another model for one message; the reply records it.
    conversation = _conversation(client, workspace_id)
    sent = _send(
        client, workspace_id, conversation, text="你好", provider_id=provider["id"], model="writer-mini"
    )
    assert sent.status_code == 201, sent.text
    reply = _wait(client, workspace_id, sent.json()["reply"]["id"])
    assert reply["status"] == "done"
    assert reply["model"] == "writer-mini"
    assert model.requests[-1]["model"] == "writer-mini"
    assert "system" in model.requests[-1]

    # Retry with another provider (OpenAI protocol this time).
    retried = client.post(
        f"{ai}/messages/{sent.json()['reply']['id']}/retry",
        json={"request_id": str(uuid.uuid4()), "provider_id": second["id"]},
    )
    assert retried.status_code == 201, retried.text
    assert _wait(client, workspace_id, retried.json()["reply"]["id"])["model"] == "local-a"
    assert model.paths[-1] == "POST /v1/chat/completions"

    not_offered = _send(
        client, workspace_id, conversation, text="hi", provider_id=provider["id"], model="gpt-x"
    )
    assert not_offered.status_code == 422
    assert not_offered.json()["error"]["code"] == "ai_model_not_offered"
    client.patch(f"{ai}/providers/{second['id']}", json={"enabled": False})
    disabled = _send(client, workspace_id, conversation, text="hi", provider_id=second["id"])
    assert disabled.json()["error"]["code"] == "ai_provider_disabled"

    # Switching protocol re-checks the address for that protocol.
    switched = client.patch(f"{ai}/providers/{provider['id']}", json={"protocol": "openai"})
    assert switched.json()["base_url"] == "https://model.test"
    assert switched.json()["checked_at"] is None
    trimmed = client.patch(f"{ai}/providers/{provider['id']}", json={"models": ["writer-large", "x-1"]})
    assert trimmed.json()["models"] == ["writer-large", "x-1"]


def test_a_service_offers_every_listed_model_unless_some_are_chosen(
    client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    ai = _ai(workspace_id)
    listed = ["demo-model", "writer-large", "writer-mini"]
    # Nothing chosen: every model the form read from the service is offered, the default first.
    every = _provider(client, workspace_id, name="全部", model="writer-large", catalog=listed)
    assert every["all_models"] is True
    assert every["models"] == ["writer-large", "demo-model", "writer-mini"]
    assert (every["catalog_count"], every["catalog_error"]) == (3, None)
    assert every["catalog_at"] is not None
    # Some chosen: only those, as before. Choosing one by one allows many more than before.
    many = [f"m-{i:03}" for i in range(120)]
    chosen = _provider(client, workspace_id, name="指定", model="m-000", models=many)
    assert (chosen["all_models"], len(chosen["models"]), chosen["catalog_count"]) == (False, 120, 0)
    only_default = _provider(client, workspace_id, name="只用默认", model="d", all_models=False)
    assert only_default["models"] == ["d"]

    status = client.get(f"{ai}/status").json()
    offered = [(c["provider_name"], c["model"]) for c in status["choices"]]
    assert offered[:3] == [("全部", "writer-large"), ("全部", "demo-model"), ("全部", "writer-mini")]
    assert len(offered) == 3 + 120 + 1

    # A model the service lists can be used in a conversation without choosing it first.
    conversation = _conversation(client, workspace_id)
    sent = _send(
        client, workspace_id, conversation, text="你好", provider_id=every["id"], model="writer-mini"
    )
    assert sent.status_code == 201, sent.text
    assert _wait(client, workspace_id, sent.json()["reply"]["id"])["model"] == "writer-mini"

    # Switching to chosen models and back keeps each list.
    picked = client.patch(
        f"{ai}/providers/{every['id']}", json={"all_models": False, "models": ["writer-mini"]}
    ).json()
    assert (picked["models"], picked["selected_models"]) == (["writer-large", "writer-mini"], ["writer-mini"])
    back = client.patch(f"{ai}/providers/{every['id']}", json={"all_models": True}).json()
    assert back["models"] == ["writer-large", "demo-model", "writer-mini"]
    assert back["selected_models"] == ["writer-mini"]
    # Changing the default while every model is offered does not turn the list into chosen models.
    default = client.patch(f"{ai}/providers/{every['id']}", json={"model": "demo-model"}).json()
    assert default["models"] == ["demo-model", "writer-large", "writer-mini"]
    assert default["selected_models"] == ["writer-large", "writer-mini"]


def test_the_model_list_is_kept_and_refreshed_with_the_saved_key(
    app: FastAPI, client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    ai = _ai(workspace_id)
    provider = _provider(client, workspace_id, models=["writer-mini"])
    url = f"{ai}/providers/{provider['id']}/models"
    empty = client.get(url).json()
    assert empty == {"models": [], "fetched_at": None, "error": None, "stale": True}

    refreshed = client.post(f"{url}/refresh")
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["models"] == ["demo-model", "writer-large", "writer-mini"]
    assert (refreshed.json()["stale"], refreshed.json()["error"]) == (False, None)
    assert model.paths[-1] == "GET /v1/models"
    # Opening the form again shows the saved list without asking the service.
    asked = len(model.paths)
    assert client.get(url).json()["models"] == ["demo-model", "writer-large", "writer-mini"]
    assert len(model.paths) == asked
    assert client.get(f"{ai}/providers").json()[0]["catalog_count"] == 3

    # The service adds a model: refreshing picks it up.
    model.models = [*model.models, "writer-xl"]
    assert "writer-xl" in client.post(f"{url}/refresh").json()["models"]

    # A failed refresh keeps the previous list and says why.
    client.patch(
        f"{ai}/providers/{provider['id']}", json={"api_key": "sk-wrong-0000", "catalog": ["writer-mini"]}
    )
    failed = client.post(f"{url}/refresh").json()
    assert failed["models"] == ["writer-mini"]
    assert "API Key" in failed["error"]
    assert client.get(f"{ai}/providers").json()[0]["catalog_error"] == failed["error"]

    # Another address or key without a new list: the old list no longer applies.
    moved = client.patch(f"{ai}/providers/{provider['id']}", json={"base_url": "https://other.model.test/v1"})
    assert (moved.json()["catalog_count"], moved.json()["catalog_at"]) == (0, None)

    # A service offering every model gets its list when its connection is checked.
    every = _provider(client, workspace_id, name="全部")
    assert (every["all_models"], every["catalog_count"]) == (True, 0)
    checked = client.post(f"{ai}/providers/{every['id']}/check").json()
    assert checked["check_ok"] is True
    assert checked["catalog_count"] == 4
    assert len(checked["models"]) == 5  # the default "demo" and the four listed

    add_member(app, workspace_id, "editor@example.com", "editor")
    login_as(client, "editor@example.com")
    assert client.get(url).status_code == 403
    assert client.post(f"{url}/refresh").status_code == 403


def test_check_records_whether_the_model_answers(
    client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    ai = _ai(workspace_id)
    provider = _provider(client, workspace_id)
    ok = client.post(f"{ai}/providers/{provider['id']}/check").json()
    assert (ok["check_ok"], ok["check_message"]) == (True, "连接正常")

    wrong = client.patch(f"{ai}/providers/{provider['id']}", json={"api_key": "sk-wrong-0000"}).json()
    assert wrong["checked_at"] is None  # a new key needs a new check
    failed = client.post(f"{ai}/providers/{provider['id']}/check").json()
    assert failed["check_ok"] is False
    assert "API Key" in failed["check_message"]


# ---------------------------------------------------------------- chat


def test_chat_with_sources_streams_a_cited_reply(
    client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    _provider(client, workspace_id)
    base = f"/api/workspaces/{workspace_id}"
    source = client.post(
        f"{base}/sources/notes", json={"title": "窑温记录", "text": "第一窑 1280℃，釉面开片。"}
    ).json()
    conversation = _conversation(client, workspace_id)
    model.queue(Reply(text="第一窑的温度是 1280℃ [1]。"))

    sent = _send(client, workspace_id, conversation, text="第一窑多少度？", source_ids=[source["id"]])
    assert sent.status_code == 201, sent.text
    result = sent.json()
    assert result["message"]["content"] == "第一窑多少度？"
    assert result["reply"]["status"] == "running"

    reply = _wait(client, workspace_id, result["reply"]["id"])
    assert reply["status"] == "done"
    assert reply["content"] == "第一窑的温度是 1280℃ [1]。"
    assert reply["context"]["sources"] == [
        {"n": 1, "id": source["id"], "title": "窑温记录", "url": None, "kind": "note"}
    ]
    assert reply["suggestion"] is None
    prompt = model.requests[0]["messages"][-1]["content"]
    assert "[1]《窑温记录》" in prompt and "1280℃" in prompt and "问题：第一窑多少度？" in prompt
    assert model.keys == ["Bearer sk-test-0001"]

    # The next question carries the conversation so far.
    model.queue(Reply(text="开片是釉面的裂纹。"))
    follow = _send(client, workspace_id, conversation, text="开片是什么？").json()
    _wait(client, workspace_id, follow["reply"]["id"])
    roles = [m["role"] for m in model.requests[1]["messages"]]
    assert roles == ["system", "user", "assistant", "user"]

    detail = client.get(f"{_ai(workspace_id)}/conversations/{conversation}").json()
    assert detail["title"] == "第一窑多少度？"
    assert [m["role"] for m in detail["messages"]] == ["user", "assistant", "user", "assistant"]


def test_the_same_request_is_answered_once(client: TestClient, workspace_id: str, model: FakeModel) -> None:
    _provider(client, workspace_id)
    conversation = _conversation(client, workspace_id)
    request_id = str(uuid.uuid4())
    first = _send(client, workspace_id, conversation, text="你好", request_id=request_id).json()
    _wait(client, workspace_id, first["reply"]["id"])
    again = _send(client, workspace_id, conversation, text="你好", request_id=request_id)
    assert again.status_code == 201
    assert again.json()["reply"]["id"] == first["reply"]["id"]
    assert len(model.requests) == 1
    other = _conversation(client, workspace_id)
    assert _send(client, workspace_id, other, text="你好", request_id=request_id).status_code == 409


def test_one_reply_at_a_time_per_conversation(
    client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    _provider(client, workspace_id)
    busy, free = _conversation(client, workspace_id), _conversation(client, workspace_id)
    gate = threading.Event()
    model.queue(Reply(text="慢慢生成的一段回复", gate=gate), Reply(text="另一个对话"))
    try:
        slow = _send(client, workspace_id, busy, text="第一个问题").json()
        _until(lambda: len(model.requests) == 1)  # the slow reply took the first queued answer
        blocked = _send(client, workspace_id, busy, text="第二个问题")
        assert blocked.status_code == 409
        assert blocked.json()["error"]["code"] == "generation_running"

        # Other conversations and other requests are not held up.
        quick = _send(client, workspace_id, free, text="别的问题").json()
        assert _wait(client, workspace_id, quick["reply"]["id"])["content"] == "另一个对话"
        listing = client.get(f"{_ai(workspace_id)}/conversations").json()
        assert {c["id"]: c["running"] for c in listing} == {busy: True, free: False}
        partial = client.get(f"{_ai(workspace_id)}/messages/{slow['reply']['id']}").json()
        assert partial["status"] == "running"
    finally:
        gate.set()
    assert _wait(client, workspace_id, slow["reply"]["id"])["content"] == "慢慢生成的一段回复"
    assert _send(client, workspace_id, busy, text="第二个问题").status_code == 201


def test_stopping_a_reply_keeps_what_was_generated(
    client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    _provider(client, workspace_id)
    conversation = _conversation(client, workspace_id)
    gate = threading.Event()
    model.queue(Reply(text="前半段……后半段", gate=gate))
    try:
        sent = _send(client, workspace_id, conversation, text="写点什么").json()
        stopped = client.post(f"{_ai(workspace_id)}/messages/{sent['reply']['id']}/cancel").json()
        assert (stopped["status"], stopped["error_message"]) == ("cancelled", "已停止生成")
    finally:
        gate.set()
    time.sleep(0.2)
    final = client.get(f"{_ai(workspace_id)}/messages/{sent['reply']['id']}").json()
    assert final["status"] == "cancelled"  # the worker does not overwrite a stopped reply
    assert _send(client, workspace_id, conversation, text="继续").status_code == 201


def test_model_failures_are_shown_and_can_be_retried_after_fixing_the_address(
    client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    ai = _ai(workspace_id)
    provider = _provider(
        client, workspace_id, base_url="https://down.model.test/v1", api_key="sk-synthetic-1111"
    )
    conversation = _conversation(client, workspace_id)
    sent = _send(client, workspace_id, conversation, text="你好").json()
    failed = _wait(client, workspace_id, sent["reply"]["id"])
    assert (failed["status"], failed["error_code"]) == ("failed", "model_unavailable")
    assert "无法连接模型服务" in failed["error_message"]

    client.patch(f"{ai}/providers/{provider['id']}", json={"base_url": "https://model.test/v1"})
    model.queue(Reply(text="恢复了"))
    retried = client.post(f"{ai}/messages/{failed['id']}/retry", json={"request_id": str(uuid.uuid4())})
    assert retried.status_code == 201, retried.text
    assert retried.json()["message"]["id"] == sent["message"]["id"]
    assert _wait(client, workspace_id, retried.json()["reply"]["id"])["content"] == "恢复了"
    assert model.keys == ["Bearer sk-synthetic-1111"]
    assert model.requests[0]["messages"][-1]["content"] == "问题：你好"
    assert [m["role"] for m in model.requests[0]["messages"]] == ["system", "user"]

    client.patch(f"{ai}/providers/{provider['id']}", json={"api_key": "sk-wrong-0000"})
    sent = _send(client, workspace_id, conversation, text="再问一次").json()
    rejected = _wait(client, workspace_id, sent["reply"]["id"])
    assert (rejected["error_code"], rejected["status"]) == ("model_auth", "failed")


def test_an_unreadable_key_and_a_missing_model_block_sending(
    app: FastAPI, client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    conversation = _conversation(client, workspace_id)
    missing = _send(client, workspace_id, conversation, text="你好")
    assert (missing.status_code, missing.json()["error"]["code"]) == (409, "ai_not_configured")

    _provider(client, workspace_id)
    original = app.state.secret_box
    try:
        app.state.secret_box = SecretBox(b"the secret key was replaced")
        status = client.get(f"{_ai(workspace_id)}/status").json()
        assert (status["available"], status["reason"]) == (False, "key_unreadable")
        blocked = _send(client, workspace_id, conversation, text="你好")
        assert blocked.json()["error"]["code"] == "ai_key_unreadable"
        assert client.get(f"{_ai(workspace_id)}/providers").json()[0]["key_status"] == "unreadable"
    finally:
        app.state.secret_box = original
    assert model.requests == []


def test_conversations_are_private(
    app: FastAPI, client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    conversation = _conversation(client, workspace_id)
    add_member(app, workspace_id, "editor@example.com", "editor")
    login_as(client, "editor@example.com")
    assert client.get(f"{_ai(workspace_id)}/conversations/{conversation}").status_code == 404
    assert client.get(f"{_ai(workspace_id)}/conversations").json() == []
    add_member(app, workspace_id, "viewer@example.com", "viewer")
    login_as(client, "viewer@example.com")
    assert client.get(f"{_ai(workspace_id)}/conversations").status_code == 403


# ---------------------------------------------------------------- suggestions


def _work_with_text(client: TestClient, workspace_id: str) -> tuple[Editor, str]:
    editor = Editor(client, workspace_id, title="青瓷")
    editor.save("青瓷", doc(para("这个杯子的颜色很好看很好看。"), para("第二段。")))
    return editor, _conversation(client, workspace_id, editor.work["id"])


def test_polishing_a_selection_makes_a_suggestion_that_changes_nothing_yet(
    client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    _provider(client, workspace_id)
    editor, conversation = _work_with_text(client, workspace_id)
    selection = {"start": 1, "end": 15, "text": "这个杯子的颜色很好看很好看。", "inline": True}
    model.queue(Reply(text="这只杯子的**釉色**十分动人。"))
    sent = _send(
        client,
        workspace_id,
        conversation,
        task="polish",
        document_id=editor.document_id,
        draft_version=editor.version,
        selection=selection,
    ).json()
    assert sent["message"]["content"] == "润色选中的文字"
    reply = _wait(client, workspace_id, sent["reply"]["id"])
    suggestion = reply["suggestion"]
    assert suggestion["kind"] == "replace"
    assert suggestion["status"] == "pending"
    assert suggestion["original"] == "这个杯子的颜色很好看很好看。"
    assert suggestion["selection"] == selection
    assert suggestion["base_draft_version"] == editor.version
    assert suggestion["base_revision_id"] == editor.revisions()[0]["id"]
    assert suggestion["inline"] is True
    assert suggestion["fragment"] == [
        {"type": "text", "text": "这只杯子的"},
        {"type": "text", "text": "釉色", "marks": [{"type": "bold"}]},
        {"type": "text", "text": "十分动人。"},
    ]
    system = model.requests[0]["messages"][0]["content"]
    assert "润色" in system and "不要用标题" in system
    assert "<<<\n这个杯子的颜色很好看很好看。\n>>>" in model.requests[0]["messages"][-1]["content"]
    assert editor.draft()["body"] == doc(para("这个杯子的颜色很好看很好看。"), para("第二段。"))

    for task in ("polish", "shorten", "rewrite"):
        missing = _send(client, workspace_id, conversation, task=task, document_id=editor.document_id)
        assert missing.json()["error"]["code"] == "selection_required"


def test_accepting_records_revisions_and_can_be_reverted(
    client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    ai = _ai(workspace_id)
    _provider(client, workspace_id)
    editor, conversation = _work_with_text(client, workspace_id)
    model.queue(Reply(text="## 来历\n\n- 龙泉窑\n- 南宋\n\n这是一段新写的正文。"))
    sent = _send(
        client, workspace_id, conversation, task="draft", text="补一段来历", document_id=editor.document_id
    ).json()
    suggestion = _wait(client, workspace_id, sent["reply"]["id"])["suggestion"]
    assert suggestion["kind"] == "insert"
    assert suggestion["fragment"] == [
        {"type": "heading", "attrs": {"level": 2}, "content": [{"type": "text", "text": "来历"}]},
        {
            "type": "bulletList",
            "content": [
                {"type": "listItem", "content": [para("龙泉窑")]},
                {"type": "listItem", "content": [para("南宋")]},
            ],
        },
        para("这是一段新写的正文。"),
    ]

    # The editor applies the suggestion and saves through the normal endpoints.
    original = doc(para("这个杯子的颜色很好看很好看。"), para("第二段。"))
    before = editor.save("青瓷", original, reason="ai_before")
    after = editor.save(
        "青瓷",
        {"type": "doc", "content": [*original["content"], *suggestion["fragment"]]},
        reason="ai_accept",
    )
    assert (before["created"], after["revision"]["reason"]) == (False, "ai_accept")
    accepted = client.post(
        f"{ai}/suggestions/{suggestion['id']}/accept",
        json={"before_revision_id": before["revision"]["id"], "after_revision_id": after["revision"]["id"]},
    )
    assert accepted.status_code == 200, accepted.text
    assert accepted.json()["status"] == "accepted"
    assert accepted.json()["decided_by_name"] == "Owner"
    again = client.post(
        f"{ai}/suggestions/{suggestion['id']}/accept",
        json={"before_revision_id": before["revision"]["id"], "after_revision_id": after["revision"]["id"]},
    )
    assert again.json()["error"]["code"] == "suggestion_decided"
    assert client.post(f"{ai}/suggestions/{suggestion['id']}/discard").status_code == 409

    reverted = client.post(
        f"{ai}/suggestions/{suggestion['id']}/revert", json={"draft_version": editor.version}
    )
    assert reverted.status_code == 200, reverted.text
    body = reverted.json()
    assert body["suggestion"]["status"] == "reverted"
    assert body["result"]["revision"]["reason"] == "restore"
    assert body["result"]["revision"]["restored_from_id"] == before["revision"]["id"]
    assert editor.draft()["body"] == original
    reasons = [r["reason"] for r in editor.revisions()]
    assert reasons == ["restore", "ai_accept", "save"]


def test_discarding_and_checks_on_accept(
    app: FastAPI, client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    ai = _ai(workspace_id)
    _provider(client, workspace_id)
    editor, conversation = _work_with_text(client, workspace_id)
    other = Editor(client, workspace_id, title="别的作品")
    other_rev = other.save("别的作品", doc(para("x")))["revision"]["id"]
    sent = _send(client, workspace_id, conversation, task="outline", document_id=editor.document_id).json()
    suggestion = _wait(client, workspace_id, sent["reply"]["id"])["suggestion"]

    wrong = client.post(
        f"{ai}/suggestions/{suggestion['id']}/accept",
        json={"before_revision_id": other_rev, "after_revision_id": other_rev},
    )
    assert wrong.json()["error"]["code"] == "wrong_document"
    discarded = client.post(f"{ai}/suggestions/{suggestion['id']}/discard").json()
    assert discarded["status"] == "discarded"
    assert (
        client.post(f"{ai}/suggestions/{suggestion['id']}/revert", json={"draft_version": 1}).status_code
        == 409
    )

    other_conversation = _conversation(client, workspace_id, other.work["id"])
    mismatch = _send(client, workspace_id, other_conversation, task="outline", document_id=editor.document_id)
    assert mismatch.json()["error"]["code"] == "wrong_work"


def test_manual_editing_works_while_the_model_is_down(
    client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    _provider(client, workspace_id, base_url="https://down.model.test/v1")
    editor, conversation = _work_with_text(client, workspace_id)
    sent = _send(client, workspace_id, conversation, task="outline", document_id=editor.document_id).json()
    assert editor.autosave("青瓷", doc(para("一边等一边改。"))).status_code == 200
    assert _wait(client, workspace_id, sent["reply"]["id"])["status"] == "failed"
    assert editor.save("青瓷", doc(para("一边等一边改。")))["created"] is True


def test_adapting_a_platform_version_proposes_title_text_and_topics(
    client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    _provider(client, workspace_id)
    editor, conversation = _work_with_text(client, workspace_id)
    base = f"/api/workspaces/{workspace_id}"
    work = client.post(
        f"{base}/works/{editor.work['id']}/variants", json={"platforms": ["xiaohongshu"]}
    ).json()
    variant_id = work["documents"][1]["id"]
    draft = client.get(f"{base}/documents/{variant_id}/draft").json()

    model.queue(
        Reply(
            text="**标题：** 青瓷杯｜春天的颜色\n正文：\n## 釉色\n这只杯子的颜色很好看。\n\n第二段。\n"
            "话题：#青瓷 陶艺、 手作"
        )
    )
    sent = _send(
        client,
        workspace_id,
        conversation,
        task="adapt",
        document_id=variant_id,
        draft_version=draft["version"],
    ).json()
    assert sent["message"]["content"] == "按平台改写"
    suggestion = _wait(client, workspace_id, sent["reply"]["id"])["suggestion"]
    assert suggestion["kind"] == "adapt"
    assert suggestion["fields"] == {"title": "青瓷杯｜春天的颜色", "tags": ["青瓷", "陶艺", "手作"]}
    assert suggestion["replacement"] == "釉色\n这只杯子的颜色很好看。\n\n第二段。"
    assert suggestion["fragment"] == [
        para("釉色"),
        para("这只杯子的颜色很好看。"),
        {"type": "paragraph"},
        para("第二段。"),
    ]
    prompt = model.requests[0]["messages"][-1]["content"]
    assert "目标平台：小红书（图文）" in prompt and "标题不超过 20 个字" in prompt
    assert "话题：" in model.requests[0]["messages"][0]["content"]

    on_master = _send(client, workspace_id, conversation, task="adapt", document_id=editor.document_id)
    assert on_master.json()["error"]["code"] == "variant_required"

    # Without labels the whole reply is taken as text.
    model.queue(Reply(text="只有正文的回复。"))
    plain = _send(client, workspace_id, conversation, task="adapt", document_id=variant_id).json()
    suggestion = _wait(client, workspace_id, plain["reply"]["id"])["suggestion"]
    assert (suggestion["fields"], suggestion["replacement"]) == ({"tags": []}, "只有正文的回复。")
