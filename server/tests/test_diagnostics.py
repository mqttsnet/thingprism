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

SECRETS = {
    "account name": "主号",
    "account email": "chen@example.org",
    "owner email": OWNER["email"],
    "log email": "someone@example.org",
    "key in the log": "sk-test-0001-abcdef",
}


def test_the_package_holds_states_and_counts_but_no_secrets(
    app: FastAPI, client: TestClient, workspace_id: str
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
    logging.getLogger("thingprism.test").warning(
        "发送失败 someone@example.org api_key=%s 10.1.2.3 tpr_0123456789abcdef", SECRETS["key in the log"]
    )

    response = client.get(f"/api/workspaces/{workspace_id}/diagnostics")

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/zip"
    assert 'filename="thingprism-diagnostics-' in response.headers["content-disposition"]
    archive = zipfile.ZipFile(io.BytesIO(response.content))
    assert sorted(archive.namelist()) == ["README.txt", "logs.txt", "summary.json", "workspace.json"]
    text = {name: archive.read(name).decode() for name in archive.namelist()}
    everything = "\n".join(text.values())
    for what, value in SECRETS.items():
        assert value not in everything, f"the package contains the {what}"

    summary = json.loads(text["summary.json"])
    assert summary["database"] == app.state.engine.dialect.name
    assert summary["schema_revision"] == summary["schema_head"]
    assert json.loads(text["workspace.json"])["accounts"] == 1
    assert "发送失败" in text["logs.txt"] and "10.1.2.3" not in text["logs.txt"]


def test_only_admins_export_diagnostics(app: FastAPI, client: TestClient, workspace_id: str) -> None:
    add_member(app, workspace_id, "op@example.com", "member")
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
