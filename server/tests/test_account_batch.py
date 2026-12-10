"""Several accounts at once (the batch bar on 平台账号) and a pasted list of proxies."""

import uuid
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from thingprism.modules.accounts.models import AccountLease

from .conftest import add_member, login_as


def _batch(client: TestClient, base: str, ids: list[str], **change: Any) -> Any:
    return client.post(f"{base}/accounts/batch", json={"account_ids": ids, "change": change})


def test_one_change_to_several_accounts(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    base = f"/api/workspaces/{workspace_id}"
    add_member(app, workspace_id, "op@example.com", "operator")
    op = next(m["user_id"] for m in client.get(f"{base}/members").json() if m["email"] == "op@example.com")
    a, b, c = (
        client.post(f"{base}/accounts", json={"platform": platform, "name": name}).json()["id"]
        for platform, name in (
            ("douyin", "抖音主号"),
            ("xiaohongshu", "小红书主号"),
            ("kuaishou", "快手主号"),
        )
    )

    def get(account_id: str) -> dict[str, Any]:
        return client.get(f"{base}/accounts/{account_id}").json()

    def updates() -> int:
        return [e["action"] for e in client.get(f"{base}/audit").json()["items"]].count("account.updated")

    # Tags: added once, trimmed, and a repeat changes nothing (no extra audit entries).
    done = _batch(client, base, [a, b], action="add_tags", tags=["矩阵", " 主推 "]).json()
    assert done == {"done": [a, b], "skipped": []}
    assert get(a)["tags"] == ["矩阵", "主推"] and get(b)["tags"] == ["矩阵", "主推"]
    before = updates()
    _batch(client, base, [a, b], action="add_tags", tags=["矩阵"])
    assert updates() == before
    _batch(client, base, [a], action="remove_tags", tags=["矩阵"])
    assert get(a)["tags"] == ["主推"] and get(b)["tags"] == ["矩阵", "主推"]

    # Owner, set and cleared.
    _batch(client, base, [a, b], action="set_owner", owner_id=op)
    assert get(a)["owner_name"] == "op" and get(b)["owner_name"] == "op"
    _batch(client, base, [b], action="set_owner", owner_id=None)
    assert get(b)["owner_id"] is None

    # Proxy and runner. A busy account keeps its environment and says why.
    proxy = client.post(
        f"{base}/proxies/import", json={"proxies": [{"name": "家宽 1", "host": "203.0.113.7", "port": 8080}]}
    ).json()["created"][0]
    with app.state.session_factory.begin() as session:
        session.add(
            AccountLease(
                account_id=uuid.UUID(c),
                workspace_id=uuid.UUID(workspace_id),
                holder_kind="takeover",
                holder_id=uuid.uuid4(),
            )
        )
    result = _batch(client, base, [a, b, c], action="set_proxy", proxy_id=proxy["id"]).json()
    assert result["done"] == [a, b]
    assert [(s["name"], "正在使用" in s["reason"]) for s in result["skipped"]] == [("快手主号", True)]
    assert get(a)["environment"]["proxy_name"] == "家宽 1" and get(c)["environment"]["proxy_id"] is None
    assert next(p for p in client.get(f"{base}/proxies").json() if p["id"] == proxy["id"])["accounts"] == 2
    _batch(client, base, [b], action="set_proxy", proxy_id=None)
    assert get(b)["environment"]["proxy_id"] is None
    spare = client.post(f"{base}/runners", json={"name": "备用电脑"}).json()
    _batch(client, base, [a], action="set_runner", runner_id=spare["id"])
    assert get(a)["environment"]["runner_name"] == "备用电脑"

    # Grants: added to what is there, and taken away.
    _batch(client, base, [a, b], action="grant", user_ids=[op])
    assert get(a)["grants"] == [op] and get(b)["grants"] == [op]
    _batch(client, base, [b], action="revoke", user_ids=[op])
    assert get(b)["grants"] == []

    # An operator may pause and resume only the accounts granted to them; nothing else in bulk.
    operator = TestClient(app)
    login_as(operator, "op@example.com")
    paused = _batch(operator, base, [a, b], action="pause", reason="平台活动期间").json()
    assert paused["done"] == [a]
    assert [s["name"] for s in paused["skipped"]] == ["小红书主号"]
    assert get(a)["paused_reason"] == "平台活动期间" and not get(b)["paused"]
    assert _batch(operator, base, [a], action="resume").json()["done"] == [a]
    assert not get(a)["paused"]
    refused = _batch(operator, base, [a], action="add_tags", tags=["x"])
    assert refused.status_code == 403

    # Delete: unknown IDs are named as skipped, the busy account stays.
    gone = _batch(client, base, [b, c, str(uuid.uuid4())], action="delete").json()
    assert gone["done"] == [b]
    assert [s["reason"] for s in gone["skipped"]][1] == "账号不存在"
    names = {x["name"] for x in client.get(f"{base}/accounts").json()}
    assert names == {"抖音主号", "快手主号"}


def test_a_pasted_list_of_proxies(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    base = f"/api/workspaces/{workspace_id}/proxies"
    client.post(base, json={"name": "已有", "host": "203.0.113.1", "port": 3128})
    lines = [
        {"name": "203.0.113.1:3128", "host": "203.0.113.1", "port": 3128},  # already saved
        {"name": "a", "host": "Proxy.Example", "port": 8000, "username": "u1", "password": "p1"},
        {"name": "a again", "host": "proxy.example", "port": 8000, "username": "u1", "password": "p1"},
        {"name": "other user", "host": "proxy.example", "port": 8000, "username": "u2", "password": "p2"},
        {
            "name": "socks",
            "kind": "socks5",
            "host": "198.51.100.2",
            "port": 1080,
            "username": "u",
            "password": "p",
        },
        {"name": "tls", "kind": "https", "host": "198.51.100.3", "port": 443},
    ]
    response = client.post(f"{base}/import", json={"proxies": lines})
    assert response.status_code == 200, response.text
    result = response.json()
    assert [p["name"] for p in result["created"]] == ["a", "other user", "tls"]
    assert all(p["password_hint"] for p in result["created"][:2])
    assert [(s["address"], s["reason"][:6]) for s in result["skipped"]] == [
        ("203.0.113.1:3128", "已经有这个代"),
        ("proxy.example:8000", "已经有这个代"),
        ("198.51.100.2:1080", "浏览器不支持"),
    ]
    assert len(client.get(base).json()) == 4

    add_member(app, workspace_id, "op@example.com", "operator")
    operator = TestClient(app)
    login_as(operator, "op@example.com")
    assert operator.post(f"{base}/import", json={"proxies": lines[:1]}).status_code == 403
