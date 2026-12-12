"""Many accounts at once, as pasted from a spreadsheet on 平台账号 (批量添加)."""

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from .conftest import add_member, login_as


def _import(client: TestClient, base: str, *accounts: dict[str, Any]) -> Any:
    return client.post(f"{base}/accounts/import", json={"accounts": list(accounts)})


def test_a_pasted_list_adds_each_account_once(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    base = f"/api/workspaces/{workspace_id}"
    add_member(app, workspace_id, "owner2@example.com", "operator")
    member = next(
        m["user_id"] for m in client.get(f"{base}/members").json() if m["email"] == "owner2@example.com"
    )
    proxy = client.post(
        f"{base}/proxies", json={"name": "上海 1", "host": "proxy.example", "port": 8080}
    ).json()
    runner = client.post(f"{base}/runners", json={"name": "机房 A"}).json()
    client.post(f"{base}/accounts", json={"platform": "douyin", "name": "已有的号", "platform_uid": "dy_9"})

    result = _import(
        client,
        base,
        {
            "platform": "douyin",
            "name": "美食号",
            "platform_uid": "dy_1",
            "tags": ["美食", "重点"],
            "notes": "工作日更新",
            "proxy_id": proxy["id"],
            "owner_id": member,
            "runner_id": runner["id"],
        },
        {"platform": "kuaishou", "name": "家居号", "runner_id": runner["id"]},
        {"platform": "douyin", "name": "美食号"},  # repeated in the list
        {"platform": "douyin", "name": "改了名的号", "platform_uid": "dy_9"},  # same platform ID as one saved
        {"platform": "douyin", "name": "已有的号 "},  # same name as one saved
        {"platform": "kuaishou", "name": "美食号"},  # same name on another platform is another account
        {"platform": "weibo", "name": "微博号"},
        {"platform": "douyin", "name": "  "},
    )
    assert result.status_code == 200, result.text
    body = result.json()
    assert [(a["platform"], a["name"]) for a in body["created"]] == [
        ("douyin", "美食号"),
        ("kuaishou", "家居号"),
        ("kuaishou", "美食号"),
    ]
    first = body["created"][0]
    assert (
        first["platform_uid"] == "dy_1"
        and first["tags"] == ["美食", "重点"]
        and first["notes"] == "工作日更新"
    )
    assert first["owner_id"] == member and first["status"] == "logged_out"
    assert first["environment"]["proxy_name"] == "上海 1" and first["environment"]["runner_name"] == "机房 A"
    reasons = {(s["platform"], s["name"]): s["reason"] for s in body["skipped"]}
    assert reasons == {
        ("douyin", "美食号"): "已经有同名的账号",
        ("douyin", "改了名的号"): "已经有平台 ID 相同的账号",
        ("douyin", "已有的号"): "已经有同名的账号",
        ("weibo", "微博号"): reasons[("weibo", "微博号")],
        ("douyin", ""): "账号名称不能为空",
    }
    assert "平台" in reasons[("weibo", "微博号")]
    assert len(client.get(f"{base}/accounts").json()) == 4

    # Pasting the same list again adds nothing.
    again = _import(
        client, base, {"platform": "douyin", "name": "美食号"}, {"platform": "kuaishou", "name": "家居号"}
    )
    assert again.json()["created"] == [] and len(again.json()["skipped"]) == 2

    # Each new account is in the audit log, like one added by hand.
    events = client.get(f"{base}/audit", params={"group": "account"}).json()["items"]
    assert sum(e["action"] == "account.created" for e in events) == 4


def test_a_row_the_rules_refuse_does_not_stop_the_others(client: TestClient, workspace_id: str) -> None:
    base = f"/api/workspaces/{workspace_id}"
    other = "01a25629-0000-7000-8000-000000000000"
    result = _import(
        client,
        base,
        {"platform": "douyin", "name": "代理不存在", "proxy_id": other},
        {"platform": "douyin", "name": "节点不存在", "runner_id": other},
        {"platform": "douyin", "name": "负责人不是成员", "owner_id": other},
        {"platform": "douyin", "name": "好的"},
    ).json()
    assert [a["name"] for a in result["created"]] == ["好的"]
    assert [s["name"] for s in result["skipped"]] == ["代理不存在", "节点不存在", "负责人不是成员"]
    assert "成员" in result["skipped"][2]["reason"]


def test_only_admins_import_and_lists_have_a_limit(
    app: FastAPI, client: TestClient, workspace_id: str
) -> None:
    base = f"/api/workspaces/{workspace_id}"
    too_many = [{"platform": "douyin", "name": f"号 {i}"} for i in range(201)]
    assert client.post(f"{base}/accounts/import", json={"accounts": too_many}).status_code == 422
    assert client.post(f"{base}/accounts/import", json={"accounts": []}).status_code == 422
    add_member(app, workspace_id, "op@example.com", "operator")
    login_as(client, "op@example.com")
    assert _import(client, base, {"platform": "douyin", "name": "运营加的号"}).status_code == 403


def test_skipped_rows_come_back_with_the_row_they_were_sent_with(
    client: TestClient, workspace_id: str
) -> None:
    base = f"/api/workspaces/{workspace_id}"
    client.post(f"{base}/accounts", json={"platform": "douyin", "name": "已有的号"})
    result = _import(
        client,
        base,
        {"platform": "douyin", "name": "新号", "row": 5},
        {"platform": "douyin", "name": "已有的号", "row": 6},
        {"platform": "weibo", "name": "微博号", "row": 9},
        {"platform": "douyin", "name": "新号", "row": 12},
        {"platform": "kuaishou", "name": "没写行号的重复"},
        {"platform": "kuaishou", "name": "没写行号的重复"},
    )
    assert result.status_code == 200, result.text
    body = result.json()
    assert [a["name"] for a in body["created"]] == ["新号", "没写行号的重复"]
    assert [(s["row"], s["name"]) for s in body["skipped"]] == [
        (6, "已有的号"),
        (9, "微博号"),
        (12, "新号"),
        (None, "没写行号的重复"),
    ]
    # Rows are numbered from 1, as a spreadsheet numbers them.
    assert _import(client, base, {"platform": "douyin", "name": "第零行", "row": 0}).status_code == 422
