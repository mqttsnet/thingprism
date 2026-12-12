"""AI tasks: the agent works through ThingPrism's own tools, waits for a member before publishing,
can be stopped and continued, and runs on a schedule. The model is scripted (``FakeModel``)."""

import json
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from thingprism.core import hooks
from thingprism.core.invocation import ViaKind
from thingprism.integrations.llm import Endpoint
from thingprism.integrations.llm.tools import ToolSpec, Usage, _openai_usage, chat_with_tools
from thingprism.modules.agent import service as agent
from thingprism.modules.agent.models import AgentSchedule, AgentStep, AgentTask
from thingprism.modules.agent.schemas import Repeat
from thingprism.modules.ai.models import Suggestion

from .conftest import add_member, login_as
from .fakes import FakeModel, FakeWeb, Reply, outbound
from .test_publishing import Desk


@pytest.fixture
def model(app: FastAPI, client: TestClient) -> Iterator[FakeModel]:
    fake = FakeModel()
    previous = app.state.outbound
    app.state.outbound = outbound(fake, FakeWeb())
    runner = app.state.agent_runner
    runner.deps.outbound = app.state.outbound
    yield fake
    runner.deps.outbound = previous
    app.state.outbound = previous


def _base(workspace_id: str) -> str:
    return f"/api/workspaces/{workspace_id}/agent"


def _provider(client: TestClient, workspace_id: str, protocol: str = "openai") -> None:
    response = client.post(
        f"/api/workspaces/{workspace_id}/ai/providers",
        json={
            "name": "测试模型",
            "protocol": protocol,
            "base_url": "https://model.test" + ("" if protocol == "anthropic" else "/v1"),
            "model": "demo",
            "api_key": "sk-test-0001",
        },
    )
    assert response.status_code == 201, response.text


def _start(client: TestClient, workspace_id: str, goal: str = "看看工作区", **extra: Any) -> dict[str, Any]:
    body = {"goal": goal, "request_id": str(uuid.uuid4()), "timezone": "Asia/Shanghai", **extra}
    response = client.post(f"{_base(workspace_id)}/tasks", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def _wait(
    client: TestClient, workspace_id: str, task_id: str, *statuses: str, timeout: float = 8
) -> dict[str, Any]:
    wanted = statuses or ("done", "failed", "stopped", "waiting")
    deadline = time.monotonic() + timeout
    while True:
        task = client.get(f"{_base(workspace_id)}/tasks/{task_id}").json()
        if task["status"] in wanted:
            return task
        assert time.monotonic() < deadline, (
            f"task stayed {task['status']}: {json.dumps(task, ensure_ascii=False)[:800]}"
        )
        time.sleep(0.02)


def _tools(step_list: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return [(s["tool"], s["status"]) for s in step_list if s["kind"] == "tool"]


def _step(task: dict[str, Any], tool: str) -> dict[str, Any]:
    return next(s for s in task["steps"] if s["tool"] == tool)


def _tool_messages(request: dict[str, Any]) -> list[str]:
    """Tool results the model was given, in either protocol."""
    texts: list[str] = []
    for message in request["messages"]:
        if message.get("role") == "tool":
            texts.append(message["content"])
        elif isinstance(message.get("content"), list):
            texts += [b["content"] for b in message["content"] if b.get("type") == "tool_result"]
    return texts


# ---------------------------------------------------------------- the model client


@pytest.mark.parametrize("protocol", ["openai", "anthropic"])
def test_tool_calls_round_trip_in_both_protocols(protocol: str) -> None:
    fake = FakeModel()
    fake.queue(Reply(text="先看看。", calls=[("list_works", {"query": "陶杯"})]), Reply(text="有 1 篇。"))
    transport = outbound(fake, FakeWeb()).transport
    base = "https://model.test" if protocol == "anthropic" else "https://model.test/v1"
    endpoint = Endpoint(base, "demo", "sk-test-0001", protocol)  # type: ignore[arg-type]
    spec = ToolSpec("list_works", "列出作品", {"type": "object", "properties": {"query": {"type": "string"}}})
    messages: list[dict[str, Any]] = [
        {"role": "system", "content": "你是助手"},
        {"role": "user", "content": "有几篇？"},
    ]

    first = chat_with_tools(endpoint, messages, [spec], transport=transport)
    assert first.text == "先看看。" and first.stop == "tool_use"
    assert first.usage == Usage(input_tokens=100, output_tokens=20, cached_input_tokens=40)
    assert [(c.name, c.arguments) for c in first.calls] == [("list_works", {"query": "陶杯"})]
    call = first.calls[0]
    messages += [
        {
            "role": "assistant",
            "content": first.text,
            "tool_calls": [{"id": call.id, "name": call.name, "arguments": call.arguments}],
        },
        {
            "role": "tool",
            "tool_call_id": call.id,
            "name": call.name,
            "content": '{"total": 1}',
            "is_error": False,
        },
    ]
    second = chat_with_tools(endpoint, messages, [spec], transport=transport)
    assert second.text == "有 1 篇。" and second.calls == [] and second.stop == "end"

    sent = fake.requests[1]
    assert sent.get("stream") in (None, False)
    if protocol == "anthropic":
        assert sent["system"] == "你是助手"
        assert sent["tools"][0]["input_schema"]["properties"]["query"] == {"type": "string"}
        assert [m["role"] for m in sent["messages"]] == ["user", "assistant", "user"]
        assert sent["messages"][1]["content"][1] == {
            "type": "tool_use",
            "id": call.id,
            "name": "list_works",
            "input": {"query": "陶杯"},
        }
        assert sent["messages"][2]["content"][0]["tool_use_id"] == call.id
    else:
        assert sent["tools"][0]["function"]["name"] == "list_works"
        assert sent["messages"][2]["tool_calls"][0]["function"]["arguments"] == '{"query": "陶杯"}'
        assert sent["messages"][3] == {"role": "tool", "tool_call_id": call.id, "content": '{"total": 1}'}


def test_arguments_that_are_not_json_are_kept_for_the_agent_to_report() -> None:
    def broken(request: httpx2.Request) -> httpx2.Response:
        call = {"id": "c1", "function": {"name": "get_work", "arguments": "{oops"}}
        return httpx2.Response(200, json={"choices": [{"message": {"content": None, "tool_calls": [call]}}]})

    answer = chat_with_tools(
        Endpoint("https://model.test/v1", "demo"),
        [{"role": "user", "content": "x"}],
        [],
        transport=httpx2.MockTransport(broken),
    )
    assert answer.calls[0].arguments is None and answer.calls[0].raw == "{oops"
    assert answer.usage is None


def test_usage_reads_reasoning_and_deepseek_cache_hits() -> None:
    usage = _openai_usage(
        {
            "prompt_tokens": 900,
            "completion_tokens": 300,
            "prompt_cache_hit_tokens": 640,
            "completion_tokens_details": {"reasoning_tokens": 120},
        }
    )
    assert usage == Usage(input_tokens=900, output_tokens=300, cached_input_tokens=640, reasoning_tokens=120)
    assert _openai_usage({"prompt_tokens": -1, "completion_tokens": True}) == Usage()


# ---------------------------------------------------------------- tasks


def test_a_task_looks_around_with_tools_and_reports(
    client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    _provider(client, workspace_id)
    client.post(f"/api/workspaces/{workspace_id}/works", json={"title": "手作陶杯"})
    model.queue(
        Reply(text="先看看概况。", calls=[("workspace_overview", {}), ("list_works", {"query": "陶杯"})]),
        Reply(text="工作区有 1 篇作品：[手作陶杯](/w/x/works/y/edit)。"),
    )
    task = _start(client, workspace_id, "工作区里有什么？")
    assert task["status"] == "queued" and task["title"] == "工作区里有什么？"

    done = _wait(client, workspace_id, task["id"], "done", "failed")
    assert done["status"] == "done", done
    assert done["result"].startswith("工作区有 1 篇作品")
    assert [s["kind"] for s in done["steps"]] == ["user", "thought", "tool", "tool", "answer"]
    assert _tools(done["steps"]) == [("workspace_overview", "done"), ("list_works", "done")]
    works = done["steps"][3]["output"]["works"]
    assert works[0]["title"] == "手作陶杯" and works[0]["link"].endswith("/edit")
    assert done["tool_calls"] == 2

    first, second = model.requests
    assert (
        "工作区「" in first["messages"][0]["content"] and "Asia/Shanghai" in first["messages"][0]["content"]
    )
    offered = {t["function"]["name"] for t in first["tools"]}
    assert {"workspace_overview", "publish", "propose_text"} <= offered
    results = _tool_messages(second)
    assert len(results) == 2 and '"title": "手作陶杯"' in results[1]


def test_the_same_request_creates_one_task(client: TestClient, workspace_id: str, model: FakeModel) -> None:
    _provider(client, workspace_id)
    body = {"goal": "看看", "request_id": str(uuid.uuid4())}
    first = client.post(f"{_base(workspace_id)}/tasks", json=body).json()
    again = client.post(f"{_base(workspace_id)}/tasks", json=body).json()
    assert first["id"] == again["id"]
    assert client.get(f"{_base(workspace_id)}/tasks").json()["total"] == 1


def test_without_a_model_nothing_starts(client: TestClient, workspace_id: str) -> None:
    response = client.post(
        f"{_base(workspace_id)}/tasks", json={"goal": "看看", "request_id": str(uuid.uuid4())}
    )
    assert response.status_code == 409 and response.json()["error"]["code"].startswith("ai_")


@pytest.fixture
def desk(app: FastAPI, client: TestClient, workspace_id: str, model: FakeModel) -> Desk:
    _provider(client, workspace_id)
    return Desk(app, client, workspace_id)


def test_publishing_waits_for_approval_and_runs_as_the_approver(desk: Desk, model: FakeModel) -> None:
    client, ws = desk.client, desk.workspace_id
    account = desk.account("主号")
    model.queue(
        Reply(calls=[("publish", {"variant_id": desk.variant.document_id, "account_ids": [account["id"]]})]),
        Reply(text="已发布到主号。"),
    )
    task = _start(client, ws, "把陶杯发到主号")
    waiting = _wait(client, ws, task["id"], "waiting", "done", "failed")
    assert waiting["status"] == "waiting" and waiting["waiting"] == 1 and waiting["can_decide"]
    step = waiting["steps"][-1]
    assert step["status"] == "waiting" and step["risk"] == "publish"
    assert "主号" in step["summary"] and "立即" in step["summary"] and "小红书" in step["summary"]
    assert "停在发布前等你点发布" in step["summary"]  # semi-automatic unless the model asks otherwise
    assert client.get(f"{desk.base}/publish/jobs").json()["total"] == 0
    assert client.get(f"{_base(ws)}/waiting").json() == 1
    assert len(model.requests) == 1  # the model waits too

    decided = client.post(
        f"{_base(ws)}/tasks/{task['id']}/steps/{step['id']}/decision", json={"approve": True}
    )
    assert decided.status_code == 200, decided.text
    again = client.post(f"{_base(ws)}/tasks/{task['id']}/steps/{step['id']}/decision", json={"approve": True})
    assert again.status_code == 409

    done = _wait(client, ws, task["id"], "done", "failed")
    assert done["status"] == "done", done
    published = _step(done, "publish")
    assert published["status"] == "done" and published["decided_by_name"]
    job = published["output"]["jobs"][0]
    assert job["status"] == "queued" and job["account"] == "主号"
    assert desk.job(job["id"])["created_by_name"] == published["decided_by_name"]
    assert desk.job(job["id"])["mode"] == "semi"
    assert '"status": "queued"' in _tool_messages(model.requests[1])[0]


def test_the_trace_keeps_each_model_request_with_its_tokens_and_time(desk: Desk, model: FakeModel) -> None:
    client, ws = desk.client, desk.workspace_id
    account = desk.account("主号")
    model.queue(
        Reply(
            text="发到主号。",
            calls=[("publish", {"variant_id": desk.variant.document_id, "account_ids": [account["id"]]})],
        ),
        Reply(text="已发布到主号。"),
    )
    task = _start(client, ws, "把陶杯发到主号")
    waiting = _wait(client, ws, task["id"], "waiting", "done", "failed")
    step = _step(waiting, "publish")
    client.post(f"{_base(ws)}/tasks/{task['id']}/steps/{step['id']}/decision", json={"approve": True})
    done = _wait(client, ws, task["id"], "done", "failed")
    assert done["status"] == "done", done

    # The task page is unchanged: model requests are part of the trace only.
    assert [s["kind"] for s in done["steps"]] == ["user", "thought", "tool", "answer"]
    published = _step(done, "publish")
    assert published["duration_ms"] is not None and published["duration_ms"] >= 0
    assert done["usage"] == {
        "model_calls": 2,
        "input_tokens": 200,
        "output_tokens": 40,
        "cached_input_tokens": 80,
        "reasoning_tokens": 0,
    }
    with desk.app.state.session_factory() as session:
        steps = list(
            session.scalars(
                select(AgentStep).where(AgentStep.task_id == uuid.UUID(task["id"])).order_by(AgentStep.seq)
            )
        )
    requests = [s for s in steps if s.kind == "model"]
    assert len(requests) == 2 and requests[0].model == "demo" and requests[0].duration_ms is not None
    assert requests[0].usage == {
        "input_tokens": 100,
        "output_tokens": 20,
        "cached_input_tokens": 40,
        "reasoning_tokens": 0,
    }
    children = {s.kind: s.parent_step_id for s in steps if s.kind != "model"}
    assert children == {
        "user": None,
        "thought": requests[0].id,
        "tool": requests[0].id,
        "answer": requests[1].id,
    }


def test_hooks_can_deny_or_ask_and_see_every_call(
    client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    _provider(client, workspace_id)
    seen: list[tuple[str, str | None]] = []

    def rules(use: hooks.ToolUse) -> hooks.Verdict | None:
        assert use.via is not None and use.via.kind is ViaKind.AGENT and use.task_id
        if use.tool == "list_works":
            return hooks.Verdict(hooks.Decision.DENY, "工作区规则：AI 不能列出作品")
        if use.tool == "workspace_overview":
            return hooks.Verdict(hooks.Decision.ASK, "看概况前先问一下")
        return None

    removers = [
        hooks.on(hooks.HookEvent.PRE_TOOL_USE, rules),
        hooks.on(hooks.HookEvent.POST_TOOL_USE, lambda o: seen.append((o.use.tool, None))),
        hooks.on(hooks.HookEvent.POST_TOOL_USE_FAILURE, lambda o: seen.append((o.use.tool, o.error))),
    ]
    try:
        model.queue(
            Reply(
                calls=[
                    ("list_works", {}),
                    ("workspace_overview", {}),
                    ("get_work", {"work_id": str(uuid.uuid4())}),
                ]
            ),
            Reply(text="好了。"),
        )
        task = _start(client, workspace_id, "看看")
        waiting = _wait(client, workspace_id, task["id"], "waiting", "done", "failed")
        assert _tools(waiting["steps"]) == [
            ("list_works", "failed"),
            ("workspace_overview", "waiting"),
            ("get_work", "queued"),
        ]
        asked = _step(waiting, "workspace_overview")
        assert "看概况前先问一下" in asked["summary"] and asked["risk"] == "read"
        client.post(
            f"{_base(workspace_id)}/tasks/{task['id']}/steps/{asked['id']}/decision", json={"approve": True}
        )
        done = _wait(client, workspace_id, task["id"], "done", "failed")
    finally:
        for remove in removers:
            remove()
    assert _tools(done["steps"]) == [
        ("list_works", "failed"),
        ("workspace_overview", "done"),
        ("get_work", "failed"),
    ]
    assert "工作区规则：AI 不能列出作品" in _tool_messages(model.requests[1])[0]
    assert seen == [("workspace_overview", None), ("get_work", "作品不存在")]


def test_declining_tells_the_model_and_publishes_nothing(desk: Desk, model: FakeModel) -> None:
    client, ws = desk.client, desk.workspace_id
    account = desk.account("主号")
    model.queue(
        Reply(calls=[("publish", {"variant_id": desk.variant.document_id, "account_ids": [account["id"]]})]),
        Reply(text="好的，没有发布。"),
    )
    task = _start(client, ws, "发到主号")
    step = _wait(client, ws, task["id"], "waiting")["steps"][-1]
    client.post(
        f"{_base(ws)}/tasks/{task['id']}/steps/{step['id']}/decision",
        json={"approve": False, "note": "标题还要改"},
    )
    done = _wait(client, ws, task["id"], "done", "failed")
    assert _step(done, "publish")["status"] == "rejected" and _step(done, "publish")["note"] == "标题还要改"
    assert "成员拒绝了这个操作：标题还要改" in _tool_messages(model.requests[1])[0]
    assert client.get(f"{desk.base}/publish/jobs").json()["total"] == 0


def test_a_task_publishes_to_twenty_accounts_at_most(desk: Desk, model: FakeModel) -> None:
    client, ws = desk.client, desk.workspace_id
    many = [str(uuid.uuid4()) for _ in range(21)]
    model.queue(Reply(calls=[("publish", {"variant_id": desk.variant.document_id, "account_ids": many})]))
    task = _start(client, ws, "全部发一遍")
    done = _wait(client, ws, task["id"], "done", "failed")
    step = _step(done, "publish")
    assert step["status"] == "failed" and "account_ids" in step["error"]


def test_write_mode_asks_first_and_text_becomes_a_suggestion(
    app: FastAPI, client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    _provider(client, workspace_id)
    model.queue(
        Reply(calls=[("create_work", {"title": "春季上新", "text": "## 新品\n\n青瓷杯到了。"})]),
        Reply(text="已新建作品，正文等你采纳。"),
    )
    task = _start(client, workspace_id, "写一篇上新文案", approval="write")
    step = _wait(client, workspace_id, task["id"], "waiting")["steps"][-1]
    assert step["risk"] == "write" and step["summary"] == "新建作品"
    client.post(
        f"{_base(workspace_id)}/tasks/{task['id']}/steps/{step['id']}/decision", json={"approve": True}
    )
    done = _wait(client, workspace_id, task["id"], "done", "failed")
    output = _step(done, "create_work")["output"]
    assert "等成员在编辑器里采纳" in output["text"]

    work = client.get(f"/api/workspaces/{workspace_id}/works/{output['work_id']}").json()
    draft = client.get(f"/api/workspaces/{workspace_id}/documents/{work['master_document_id']}/draft").json()
    assert draft["body"]["content"] in ([], [{"type": "paragraph"}])  # nothing written yet
    with app.state.session_factory() as session:
        suggestion = session.scalars(select(Suggestion)).one()
        assert suggestion.status == "pending" and suggestion.kind == "insert"
        assert suggestion.document_id == uuid.UUID(work["master_document_id"])
    conversations = client.get(
        f"/api/workspaces/{workspace_id}/ai/conversations", params={"work_id": output["work_id"]}
    ).json()
    assert conversations[0]["title"].startswith("AI 任务")


def test_in_publish_mode_changes_inside_thingprism_run_by_themselves(
    client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    _provider(client, workspace_id)
    model.queue(
        Reply(calls=[("save_note", {"title": "周复盘", "text": "本周发布 3 篇。"})]), Reply(text="已保存。")
    )
    task = _start(client, workspace_id, "保存复盘")
    done = _wait(client, workspace_id, task["id"], "done", "failed")
    assert _tools(done["steps"]) == [("save_note", "done")]
    sources = client.get(f"/api/workspaces/{workspace_id}/sources").json()
    assert sources["items"][0]["title"] == "周复盘"


def test_unknown_tools_bad_arguments_and_errors_go_back_to_the_model(
    client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    _provider(client, workspace_id)
    model.queue(
        Reply(
            calls=[
                ("delete_everything", {}),
                ("get_work", {"work_id": "nope"}),
                ("get_work", {"work_id": str(uuid.uuid4())}),
            ]
        ),
        Reply(text="都失败了。"),
    )
    task = _start(client, workspace_id, "试试")
    done = _wait(client, workspace_id, task["id"], "done", "failed")
    assert done["status"] == "done"
    assert _tools(done["steps"]) == [
        ("delete_everything", "failed"),
        ("get_work", "failed"),
        ("get_work", "failed"),
    ]
    errors = _tool_messages(model.requests[1])
    assert "没有这个工具" in errors[0] and "参数有误：work_id" in errors[1] and "作品不存在" in errors[2]


def test_failures_in_a_row_and_too_many_steps_stop_a_task(
    client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    _provider(client, workspace_id)
    model.queue(Reply(calls=[("get_work", {"work_id": str(uuid.uuid4())})] * 5))
    task = _start(client, workspace_id, "找作品")
    failed = _wait(client, workspace_id, task["id"], "done", "failed")
    assert failed["status"] == "failed" and "连续 5 个操作出错" in failed["error_message"]

    model.queue(*[Reply(calls=[("workspace_overview", {})] * 10)] * 5)
    task = _start(client, workspace_id, "一直看")
    failed = _wait(client, workspace_id, task["id"], "done", "failed")
    assert (
        failed["status"] == "failed" and failed["tool_calls"] == 40 and "40 个操作" in failed["error_message"]
    )


def test_stop_then_continue_with_a_follow_up(app: FastAPI, desk: Desk, model: FakeModel) -> None:
    client, ws = desk.client, desk.workspace_id
    account = desk.account("主号")
    model.queue(
        Reply(
            calls=[
                ("publish", {"variant_id": desk.variant.document_id, "account_ids": [account["id"]]}),
                ("workspace_overview", {}),
            ]
        ),
        Reply(text="明白，只看了概况。"),
    )
    task = _start(client, ws, "发布")
    _wait(client, ws, task["id"], "waiting")
    stopped = client.post(f"{_base(ws)}/tasks/{task['id']}/stop").json()
    assert stopped["status"] == "stopped"
    assert _tools(stopped["steps"]) == [("publish", "cancelled"), ("workspace_overview", "cancelled")]

    model.requests.clear()
    follow = client.post(f"{_base(ws)}/tasks/{task['id']}/messages", json={"text": "别发了，看看概况就行"})
    assert follow.status_code == 200, follow.text
    done = _wait(client, ws, task["id"], "done", "failed")
    assert done["result"] == "明白，只看了概况。" and done["steps"][-2]["kind"] == "user"
    sent = model.requests[0]["messages"]
    assert [m["role"] for m in sent[-3:]] == ["tool", "tool", "user"]
    assert sent[-1] == {"role": "user", "content": "别发了，看看概况就行"}
    assert "成员停止了任务" in sent[-2]["content"]

    again = client.post(f"{_base(ws)}/tasks/{task['id']}/messages", json={"text": "再来"})
    assert again.status_code == 200
    _wait(client, ws, task["id"], "done", "failed")
    assert client.delete(f"{_base(ws)}/tasks/{task['id']}").status_code == 204


def test_tasks_are_private_and_tools_follow_the_role(
    app: FastAPI, client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    _provider(client, workspace_id)
    owner_task = _start(client, workspace_id, "所有者的任务")
    _wait(client, workspace_id, owner_task["id"], "done", "failed")
    add_member(app, workspace_id, "editor@example.com", "editor")
    add_member(app, workspace_id, "viewer@example.com", "viewer")

    login_as(client, "editor@example.com")
    assert client.get(f"{_base(workspace_id)}/tasks/{owner_task['id']}").status_code == 404
    assert client.get(f"{_base(workspace_id)}/tasks", params={"mine": False}).json()["total"] == 0
    model.requests.clear()
    mine = _start(client, workspace_id, "编辑的任务")
    _wait(client, workspace_id, mine["id"], "done", "failed")
    offered = {t["function"]["name"] for t in model.requests[0]["tools"]}
    assert "propose_text" in offered and "publish" not in offered and "check_logins" not in offered

    login_as(client, "viewer@example.com")
    refused = client.post(f"{_base(workspace_id)}/tasks", json={"goal": "x", "request_id": str(uuid.uuid4())})
    assert refused.status_code == 403
    tools = client.get(f"{_base(workspace_id)}/tools").json()
    assert {t["name"]: t["min_role"] for t in tools}["publish"] == "operator"
    assert len(client.get(f"{_base(workspace_id)}/templates").json()) >= 5


def test_admins_see_everyone_and_restarts_continue(
    app: FastAPI, client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    _provider(client, workspace_id)
    task = _start(client, workspace_id, "看看")
    _wait(client, workspace_id, task["id"], "done")
    assert client.get(f"{_base(workspace_id)}/tasks", params={"mine": False}).json()["total"] == 1
    with app.state.session_factory.begin() as session:
        session.execute(update(AgentTask).values(status="running"))
        assert agent.recover(session) == 1
        assert session.get(AgentTask, uuid.UUID(task["id"])).status == "queued"  # type: ignore[union-attr]


# ---------------------------------------------------------------- schedules


def test_next_run_times() -> None:
    friday_evening = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)  # 20:00 in Shanghai, a Friday
    assert agent.next_run(Repeat.DAILY, 0, "09:00", "Asia/Shanghai", friday_evening) == datetime(
        2026, 12, 12, 1, 0, tzinfo=UTC
    )
    assert agent.next_run(Repeat.WEEKDAYS, 0, "09:00", "Asia/Shanghai", friday_evening) == datetime(
        2026, 12, 14, 1, 0, tzinfo=UTC
    )
    assert agent.next_run(Repeat.WEEKLY, 2, "21:30", "Asia/Shanghai", friday_evening) == datetime(
        2026, 12, 16, 13, 30, tzinfo=UTC
    )
    assert agent.next_run(Repeat.DAILY, 0, "21:00", "Asia/Shanghai", friday_evening) == datetime(
        2026, 12, 11, 13, 0, tzinfo=UTC
    )


def test_schedules_start_tasks_and_skip_while_one_is_running(
    app: FastAPI, client: TestClient, workspace_id: str, model: FakeModel
) -> None:
    _provider(client, workspace_id)
    created = client.post(
        f"{_base(workspace_id)}/schedules",
        json={
            "name": "每日巡检",
            "goal": "巡检",
            "template": "daily_check",
            "repeat": "weekdays",
            "time": "09:00",
        },
    )
    assert created.status_code == 201, created.text
    schedule = created.json()
    assert schedule["next_run_at"] and schedule["enabled"]
    bad = client.post(f"{_base(workspace_id)}/schedules", json={"name": "x", "goal": "x", "time": "9点"})
    assert bad.status_code == 422

    model.queue(
        Reply(calls=[("publish", {"variant_id": str(uuid.uuid4()), "account_ids": [str(uuid.uuid4())]})])
    )
    past = datetime.now(UTC) - timedelta(minutes=1)
    with app.state.session_factory.begin() as session:
        session.execute(update(AgentSchedule).values(next_run_at=past))
    app.state.agent_runner.kick()
    tasks: list[dict[str, Any]] = []

    def started() -> bool:
        tasks[:] = client.get(f"{_base(workspace_id)}/tasks", params={"schedule_id": schedule["id"]}).json()[
            "items"
        ]
        return bool(tasks)

    deadline = time.monotonic() + 8
    while not started():
        assert time.monotonic() < deadline
        time.sleep(0.05)
    assert tasks[0]["schedule_name"] == "每日巡检" and tasks[0]["title"].startswith("每日巡检 · ")
    _wait(client, workspace_id, tasks[0]["id"], "waiting")

    # The task still waits: the next due time is skipped instead of piling up.
    with app.state.session_factory.begin() as session:
        session.execute(update(AgentSchedule).values(next_run_at=past))
        assert agent.start_due_schedules(session, datetime.now(UTC), app.state.secret_box) == 0
        row = session.scalars(select(AgentSchedule)).one()
        assert row.next_run_at is not None and row.next_run_at > datetime.now(UTC)

    listed = client.get(f"{_base(workspace_id)}/schedules").json()[0]
    assert listed["last_task_status"] == "waiting"
    ran = client.post(f"{_base(workspace_id)}/schedules/{schedule['id']}/run")
    assert ran.status_code == 200 and ran.json()["schedule_id"] == schedule["id"]
    assert client.delete(f"{_base(workspace_id)}/schedules/{schedule['id']}").status_code == 204
