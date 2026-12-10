"""Run inside the container by scripts/upgrade.sh: ``seed`` before the upgrade, ``verify`` after.

Uses only the standard library and the public HTTP API. What was seeded is kept in the data
volume (``/data/upgrade-check.json``) so the new container can compare.
"""

import hashlib
import http.cookiejar
import json
import secrets
import sys
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:8736"
STATE = Path("/data/upgrade-check.json")
PNG = b"\x89PNG\r\n\x1a\n" + b"upgrade-check" + b"\x00" * 64
KEY = "sk-upgrade-check-0001"

jar = http.cookiejar.CookieJar()
opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def call(method: str, path: str, body: object = None, *, raw: bytes | None = None) -> object:
    data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
    request = urllib.request.Request(BASE + path, data=data, method=method)
    request.add_header("content-type", "application/octet-stream" if raw is not None else "application/json")
    csrf = next((c.value for c in jar if c.name == "tp_csrf"), None)
    if csrf:
        request.add_header("x-csrf-token", csrf)
    with opener.open(request, timeout=30) as response:
        payload = response.read()
        if response.headers.get_content_type() == "application/json":
            return json.loads(payload) if payload else None
        return payload


def check(condition: bool, message: str) -> None:
    if not condition:
        sys.exit(f"upgrade check failed: {message}")
    print(f"ok: {message}")


def seed() -> None:
    email = f"upgrade-{secrets.token_hex(4)}@example.test"
    password = secrets.token_urlsafe(16)
    token = Path("/data/setup-token").read_text().strip()
    call("POST", "/api/setup", {"email": email, "display_name": "升级演练", "password": password, "setup_token": token})
    workspace = call("GET", "/api/workspaces")[0]["id"]
    ws = f"/api/workspaces/{workspace}"
    asset = call("POST", f"{ws}/assets?filename=upgrade.png", raw=PNG)
    work = call("POST", f"{ws}/works", {"title": "升级前的作品"})
    master = next(d for d in work["documents"] if d["kind"] == "master")
    body = {
        "type": "doc",
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "升级前写下的一段话。"}]},
            {"type": "figure", "attrs": {"assetId": asset["id"], "caption": "升级前的图片"}},
        ],
    }
    call("POST", f"{ws}/documents/{master['id']}/revisions", {"title": "升级前的作品", "body": body, "draft_version": 1})
    provider = call("POST", f"{ws}/ai/providers", {"name": "升级前的模型", "base_url": "https://model.example/v1", "model": "m", "api_key": KEY})
    STATE.write_text(
        json.dumps(
            {
                "email": email,
                "password": password,
                "workspace": workspace,
                "work": work["id"],
                "document": master["id"],
                "asset": asset["id"],
                "provider": provider["id"],
                "key_hint": provider["key_hint"],
                "schema": call("GET", "/api/health")["schema_revision"],
            }
        )
    )
    print(f"seeded on schema {json.loads(STATE.read_text())['schema']}")


def verify() -> None:
    state = json.loads(STATE.read_text())
    health = call("GET", "/api/health")
    check(health["status"] == "ok" and health["schema_revision"] == health["schema_head"], f"schema {state['schema']} → {health['schema_revision']}")
    if state["schema"] == health["schema_revision"]:
        # Same schema on both sides: nothing migrates, so no backup is taken.
        print("ok: the schema did not change, so no backup was needed")
    elif health["database"] == "sqlite":
        check(len(list(Path("/data/backups").glob("*.sqlite3"))) == 1, "one backup was taken before migrating")
    else:
        print("ok: PostgreSQL is backed up by its operator (pg_dump), not by the server")
    call("POST", "/api/auth/login", {"email": state["email"], "password": state["password"]})
    ws = f"/api/workspaces/{state['workspace']}"
    work = call("GET", f"{ws}/works/{state['work']}")
    check(work["title"] == "升级前的作品", "the work is there")
    draft = call("GET", f"{ws}/documents/{state['document']}/draft")
    figures = [n["attrs"] for n in draft["body"]["content"] if n["type"] == "figure"]
    check(figures == [{"assetId": state["asset"], "caption": "升级前的图片"}], "its text and picture are there")
    revisions = call("GET", f"{ws}/documents/{state['document']}/revisions")
    check([r["number"] for r in revisions] == [1], "its revision history is there")
    content = call("GET", f"{ws}/assets/{state['asset']}/content")
    check(hashlib.sha256(content).hexdigest() == hashlib.sha256(PNG).hexdigest(), "the file reads back byte for byte")
    providers = call("GET", f"{ws}/ai/providers")
    check([(p["id"], p["key_hint"]) for p in providers] == [(state["provider"], state["key_hint"])], "the sealed model key is kept")
    runners = call("GET", f"{ws}/runners")
    check([r["kind"] for r in runners] == ["embedded"], "the workspace got its built-in runner (本机)")
    check(call("GET", f"{ws}/insights")["totals"]["works"] == 0, "new pages work on upgraded data (复盘)")
    check(isinstance(call("GET", f"{ws}/accounts"), list), "the account list reads upgraded data (登录检查)")
    # The upgraded data takes writes: a new revision of the old work, a new work and a new file.
    body = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "升级后接着写。"}]}]}
    call("POST", f"{ws}/documents/{state['document']}/revisions", {"title": "升级前的作品", "body": body, "draft_version": draft["version"]})
    revisions = call("GET", f"{ws}/documents/{state['document']}/revisions")
    check([r["number"] for r in sorted(revisions, key=lambda r: r["number"])] == [1, 2], "the old work takes a new revision")
    texts = [n["content"][0]["text"] for n in call("GET", f"{ws}/documents/{state['document']}/draft")["body"]["content"] if n["type"] == "paragraph"]
    check(texts == ["升级后接着写。"], "its draft holds the new text")
    work = call("POST", f"{ws}/works", {"title": "升级后的作品"})
    check(call("GET", f"{ws}/works/{work['id']}")["title"] == "升级后的作品", "a new work can be created")
    asset = call("POST", f"{ws}/assets?filename=after.png", raw=PNG + b"after")
    check(call("GET", f"{ws}/assets/{asset['id']}/content") == PNG + b"after", "a new file can be stored")


if __name__ == "__main__":
    {"seed": seed, "verify": verify}[sys.argv[1]]()
