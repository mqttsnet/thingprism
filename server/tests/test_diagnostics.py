"""Diagnostics export: enough to understand a problem, nothing that identifies a person or lets someone in."""

import io
import json
import logging
import uuid
import zipfile

from fastapi import FastAPI
from fastapi.testclient import TestClient

from thingprism.modules.accounts.models import Account
from thingprism.modules.diagnostics.service import scrub

from .conftest import OWNER, add_member, login_as
from .hub import Hub

SECRETS = {
    "account name": "主号",
    "account email": "chen@example.org",
    "owner email": OWNER["email"],
    "log email": "someone@example.org",
    "key in the log": "sk-test-0001-abcdef",
    "computer": "小陈的电脑",
    "path of a tool": "/Users/chen/bin/tool",
}


def test_the_package_holds_states_and_counts_but_no_secrets(
    app: FastAPI, client: TestClient, workspace_id: str, hub: Hub
) -> None:
    with app.state.session_factory.begin() as session:
        session.add(
            Account(
                workspace_id=uuid.UUID(workspace_id),
                provider="custom",
                kind="api",
                login_method="api_key",
                name=SECRETS["account name"],
                email=SECRETS["account email"],
            )
        )
    tool = {"provider": "codex", "mode": "cli", "version": "1.2.3", "path": SECRETS["path of a tool"]}
    hub.computer(SECRETS["computer"]).set(os="macOS 27.3", tools=[tool])
    logging.getLogger("thingprism.test").warning(
        "发送失败 someone@example.org api_key=%s 10.1.2.3 tpr_0123456789abcdef", SECRETS["key in the log"]
    )

    response = client.get(f"/api/workspaces/{workspace_id}/diagnostics")

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert 'filename="thingprism-diagnostics-' in response.headers["content-disposition"]
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert sorted(archive.namelist()) == [
        "README.txt",
        "logs.txt",
        "summary.json",
        "tools.json",
        "workspace.json",
    ]
    text = {name: archive.read(name).decode() for name in archive.namelist()}
    everything = "\n".join(text.values())
    for what, value in SECRETS.items():
        assert value not in everything, f"the package contains the {what}"

    summary = json.loads(text["summary.json"])
    assert summary["database"] == app.state.engine.dialect.name
    assert summary["schema_revision"] == summary["schema_head"]
    assert json.loads(text["workspace.json"])["accounts"] == 1
    tools = json.loads(text["tools.json"])
    assert tools["accounts"] == {"custom": {"unknown": 1}} and tools["providers_not_loaded"] == {}
    [computer] = tools["computers"]
    assert computer["os"] == "macOS 27.3" and computer["tools"][0]["version"] == "1.2.3"
    assert "发送失败" in text["logs.txt"] and "10.1.2.3" not in text["logs.txt"]


def test_only_admins_export_diagnostics(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    add_member(app, workspace_id, "op@example.com", "member")
    member = TestClient(app)
    login_as(member, "op@example.com")
    assert member.get(f"/api/workspaces/{workspace_id}/diagnostics").status_code == 403


def test_scrub_removes_addresses_and_credentials() -> None:
    assert scrub("GET http://10.0.0.5:8080/a?b=c failed") == "GET <网址> failed"
    assert scrub("from /home/chen/x to a@b.example at 10.1.2.3") == "from /home/<用户>/x to <邮箱> at <IP>"
    said = {
        "Authorization: Bearer abcdef0123456789": "abcdef0123456789",
        '{"password": "hunter2"}': "hunter2",
        "cookie=a1b2c3d4; path=/": "a1b2c3d4",
        "key sk-live-abcdef0123456789": "abcdef0123456789",
        "tpr_0123456789abcdef": "0123456789abcdef",
    }
    for line, secret in said.items():
        assert secret not in scrub(line), scrub(line)
