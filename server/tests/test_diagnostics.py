"""Diagnostics export: enough to understand a problem, nothing that identifies a person or lets someone in."""

import io
import json
import logging
import zipfile

from fastapi import FastAPI
from fastapi.testclient import TestClient

from thingprism.modules.diagnostics.service import scrub

from .conftest import OWNER, add_member, login_as
from .test_publishing import Desk, desk  # noqa: F401 (fixture)

SECRETS = {
    "model key": "sk-test-0001",
    "proxy password": "secret-pass",
    "proxy host": "proxy.example",
    "account name": "主号",
    "runner name": "机房 A",
    "work title": "手作陶杯",
    "work text": "青色的釉面",
    "receipt address": "creator.example",
    "owner email": OWNER["email"],
    "log email": "someone@example.org",
}


def test_the_package_holds_states_and_counts_but_no_secrets_or_content(
    app: FastAPI,
    desk: Desk,  # noqa: F811
) -> None:
    client = desk.client
    created = client.post(
        f"{desk.base}/ai/providers",
        json={
            "name": "测试模型",
            "base_url": "https://model.test/v1",
            "model": "demo",
            "api_key": SECRETS["model key"],
        },
    )
    assert created.status_code == 201, created.text
    proxy = client.post(
        f"{desk.base}/proxies",
        json={
            "name": "上海 1",
            "host": "proxy.example",
            "port": 8080,
            "username": "u1",
            "password": "secret-pass",
        },
    )
    assert proxy.status_code == 201, proxy.text
    account = desk.account("主号")
    desk.publish(account["id"])
    task = desk.runner.next()
    assert task is not None
    desk.runner.report(
        task, "failed", message="上传失败：https://creator.example/upload?token=abc123 返回 500"
    )
    runner_token = desk.runner.http.headers["Authorization"].removeprefix("Bearer ")
    logging.getLogger("thingprism.test").warning(
        "发送失败 someone@example.org api_key=%s 10.1.2.3 %s", SECRETS["model key"], runner_token
    )

    response = client.get(f"{desk.base}/diagnostics")
    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert 'filename="thingprism-diagnostics-' in response.headers["content-disposition"]
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert sorted(archive.namelist()) == [
        "README.txt",
        "accounts.json",
        "logs.txt",
        "publishing.json",
        "summary.json",
        "workspace.json",
    ]
    text = {name: archive.read(name).decode() for name in archive.namelist()}

    everything = "\n".join(text.values())
    for what, value in {**SECRETS, "runner token": runner_token}.items():
        assert value not in everything, f"the package contains the {what}"

    summary = json.loads(text["summary.json"])
    assert summary["database"] == app.state.engine.dialect.name
    assert summary["schema_revision"] == summary["schema_head"]
    counts = json.loads(text["workspace.json"])
    assert counts["works"] == 1 and counts["platform_accounts"] == 1 and counts["publish_jobs"] == 1
    accounts = json.loads(text["accounts.json"])
    # Tests run without the built-in runner; remote runners are numbered instead of named.
    assert [(r["label"], r["online"]) for r in accounts["runners"]] == [("节点 1", True)]
    assert accounts["accounts"] == [
        {
            "platform": "xiaohongshu",
            "status": "active",
            "paused": False,
            "runner_online": True,
            "proxy_exit_changed": False,
            "count": 1,
        }
    ]
    publishing = json.loads(text["publishing.json"])
    assert publishing["jobs_by_status"] == {"failed": 1}
    assert publishing["attempts_by_outcome"] == {"failed": 1}
    [problem] = publishing["recent_problems"]
    assert problem["message"] == "上传失败：<网址> 返回 500"
    assert "发送失败 <邮箱> api_key=<已隐藏> <IP> tpr_<已隐藏>" in text["logs.txt"]


def test_only_admins_export_diagnostics(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    add_member(app, workspace_id, "op@example.com", "operator")
    member = TestClient(app)
    login_as(member, "op@example.com")
    assert member.get(f"/api/workspaces/{workspace_id}/diagnostics").status_code == 403


def test_scrub_removes_addresses_and_credentials() -> None:
    assert scrub("GET http://10.0.0.5:8080/a?b=c failed") == "GET <网址> failed"
    assert scrub("Authorization: Bearer abc.def") == "Authorization: Bearer <已隐藏>"
    assert scrub('{"password": "p@ss w"}') == '{"password": "<已隐藏> w"}'
    assert scrub("cookie=a1b2; path=/") == "cookie=<已隐藏>; path=/"
    assert scrub("sk-live-abcdef") == "sk-<已隐藏>"
    assert scrub("/Users/alice/Library/x") == "/Users/<用户>/Library/x"
    assert scrub("上传超时 30 秒") == "上传超时 30 秒"
