"""Run inside the containers by scripts/upgrade.sh, which says in which order.

    seed      the older image (0.1.0 or later): set it up and leave something of everything behind
    kill      the newer image: its migrations, killed half way as by a power cut
    block     put something in the way of its migrations
    unblock   take it away again
    verify    the newer image, on the same data: is everything there, does it work, can it be written to
    returned  the older image, on what was saved before the upgrade: is everything back

What is compared is what the API of the older image showed: every field of it, item by item (``_read``,
``_lost``). A newer image may show more, never less; what has to differ is listed in ``MOVES``. What a page
cannot show is used: passwords, a second step, keys, a computer's connection.

Uses the public HTTP API and the standard library; ``block``, ``kill`` and the look at the tables also what
is in the image. What was seeded is kept in the data volume (``/data/upgrade-check.json``) so the next
container can compare. Nothing is sent to a real service: the model's service is a stand-in in this very
process, and every other address ends in ``.invalid``, which no name server knows.
"""

import base64
import contextlib
import hmac
import http.cookiejar
import http.server
import json
import os
import re
import secrets
import signal
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

BASE = "http://127.0.0.1:8736"
STATE = Path("/data/upgrade-check.json")
COMPUTER = Path("/data/upgrade-computer")
"""The folder of the connected computer: the older image connects it, the newer one goes on with it."""
SKILL = Path("/data/upgrade-skill")
KEY = "sk-upgrade-check-0001"
OTHER_KEY = "sk-upgrade-check-0002"
OTP = "JBSWY3DPEHPK3PXP"
MODEL, ALIAS = "upgrade-model", "fast"
VENDOR_PORT = 18999
VENDOR = f"http://127.0.0.1:{VENDOR_PORT}"
TOKENS = {"prompt_tokens": 11, "completion_tokens": 7, "total_tokens": 18}

INSTALLATION = (
    "/api/auth/me",
    "/api/auth/mfa",
    "/api/backups",
    "/api/updates",
    "/api/admin/system",
    "/api/admin/users",
    "/api/admin/workspaces",
    "/api/admin/workspace-defaults",
    "/api/admin/signup-links",
    "/api/admin/announcements",
)
WORKSPACE = (
    "",
    "/members",
    "/invitations",
    "/account-settings",
    "/accounts",
    "/pools",
    "/proxies",
    "/proxy-settings",
    "/gateway",
    "/gateway/apps",
    "/gateway/models",
    "/gateway/requests",
    "/usage?days=30",
    "/devices",
    "/instances",
    "/toolkit",
    "/team/settings",
    "/team/members",
    "/team/shares",
    "/team/usage?days=30",
    "/forwards",
    "/mail",
    "/notifications/preferences",
    "/announcements",
    "/announcements/manage",
    "/log-settings",
    "/logs?limit=200",
    "/audit?limit=100",
)
ONE = {"/accounts": ("", "/environment"), "/pools": ("", "/events"), "/devices": ("/custom-tools",)}
"""What is read of each item of a list as well."""

MOVES = {
    r"\.last_login_at$": "this check signs in",
    r"\.last_seen_at$": "computers and people are there again",
    r"^/api/updates\.(current_version|deployment|latest|update_available)$": "the image's own",
    r"^/api/updates\.(checked_at|next_check_at)$": "it looks again",
    r"^/devices\[.*\]\.(version|container)$": "the image's own",
    r"^/devices\[.*\]\.(awake|clock|online|problem|routes?)$": "how the computer is at the moment",
    r"^/accounts.*\.status_reason$": "its models are read again, and nothing can be reached here",
    r"^/proxies.*\.(checked_at|error|history|latency_ms|reach|state)\b": "looked at again",
    r"^/forwards\[.*\]\.(error|last_sent_at|stopped)$": "sent to again",
    r"^/api/backups\.(can_restore|restore_by_command|restore_problem)$": "what the server can do",
}
"""What may differ after an upgrade, and why: patterns of the places that ``_lost`` names."""
GONE_TABLES = {"earlier_version_told"}
"""What migrations removed on purpose."""


class Browser:
    """One person's browser: signed in with cookies, writing with the CSRF header."""

    def __init__(self) -> None:
        self._jar = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self._jar))

    def call(self, method: str, path: str, body: object = None) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(BASE + path, data=data, method=method)
        request.add_header("content-type", "application/json")
        csrf = next((c.value for c in self._jar if c.name == "tp_csrf"), None)
        if csrf:
            request.add_header("x-csrf-token", csrf)
        try:
            with self._opener.open(request, timeout=30) as response:
                payload = response.read()
        except urllib.error.HTTPError as exc:
            sys.exit(f"upgrade check failed: {method} {path}: {exc.code} {exc.read().decode()[:500]}")
        return json.loads(payload) if payload else None

    def sign_in(self, person: dict[str, Any]) -> "Browser":
        asked = self.call("POST", "/api/auth/login", {k: person[k] for k in ("email", "password")})
        if asked["mfa_required"]:
            self.call("POST", "/api/auth/login/mfa", {"code": person["recovery_codes"].pop()})
        return self


def check(condition: bool, message: str) -> None:
    if not condition:
        sys.exit(f"upgrade check failed: {message}")
    print(f"ok: {message}")


def person(name: str) -> dict[str, Any]:
    return {
        "email": f"{name}-{secrets.token_hex(4)}@example.test",
        "password": secrets.token_urlsafe(16),
        "display_name": f"升级演练 {name}",
    }


def one_time_code(secret: str) -> str:
    """RFC 6238, as an authenticator app shows it."""
    digest = hmac.digest(base64.b32decode(secret), struct.pack(">Q", int(time.time()) // 30), "sha1")
    at = digest[-1] & 15
    return f"{(int.from_bytes(digest[at : at + 4], 'big') & 0x7FFFFFFF) % 1_000_000:06}"


def until(true: Callable[[], Any], message: str, seconds: int = 30) -> Any:
    for _ in range(seconds * 4):
        if found := true():
            return found
        time.sleep(0.25)
    sys.exit(f"upgrade check failed: {message}")


# ------------------------------------------------------------------ stand-ins


class Service(http.server.BaseHTTPRequestHandler):
    """The service of a model, and where notifications go. It answers whoever has a key with that key, and
    says what that took."""

    def _send(self, status: int, kind: str, body: bytes) -> None:
        self.send_response(status)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _known(self) -> bool:
        if self.headers.get("authorization") in (f"Bearer {KEY}", f"Bearer {OTHER_KEY}"):
            return True
        self._send(401, "application/json", b'{"error": {"message": "Incorrect API key provided"}}')
        return False

    def do_GET(self) -> None:
        if self._known():
            models = {"object": "list", "data": [{"id": MODEL, "object": "model"}]}
            self._send(200, "application/json", json.dumps(models).encode())

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["content-length"]))
        if not self._known():
            return
        if not self.path.endswith("/chat/completions"):  # a notification
            self._send(200, "application/json", b"{}")
            return
        key = self.headers["authorization"].removeprefix("Bearer ")
        about = {"id": "chatcmpl-upgrade", "created": 1, "model": MODEL}
        if not json.loads(body).get("stream"):
            choice = {"index": 0, "message": {"role": "assistant", "content": key}, "finish_reason": "stop"}
            answer = {**about, "object": "chat.completion", "choices": [choice], "usage": TOKENS}
            self._send(200, "application/json", json.dumps(answer).encode())
            return
        parts: list[dict[str, Any]] = [
            {
                "choices": [
                    {"index": 0, "delta": {"role": "assistant", "content": key}, "finish_reason": None}
                ]
            },
            {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]},
            {"choices": [], "usage": TOKENS},
        ]
        lines = [json.dumps({**about, "object": "chat.completion.chunk", **part}) for part in parts]
        self._send(200, "text/event-stream", "".join(f"data: {x}\n\n" for x in [*lines, "[DONE]"]).encode())

    def log_message(self, format: str, *_: object) -> None:
        pass


@contextlib.contextmanager
def vendor() -> Iterator[None]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", VENDOR_PORT), Service)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield
    finally:
        server.shutdown()


@contextlib.contextmanager
def computer(*join: str) -> Iterator[None]:
    """Somebody's computer that is connected to this server. It really runs, next to the server."""
    command = ["thingprism", "runner", "--dir", str(COMPUTER), *join]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        yield
    except SystemExit:
        process.terminate()
        print(process.communicate()[0])
        raise
    finally:
        process.terminate()
        process.wait(20)


def ask(app_key: str) -> None:
    """Another program asks a model through the gateway, by the name it was given here."""
    body = {"model": ALIAS, "messages": [{"role": "user", "content": "升级演练"}]}
    request = urllib.request.Request(f"{BASE}/v1/chat/completions", data=json.dumps(body).encode())
    request.add_header("content-type", "application/json")
    request.add_header("authorization", f"Bearer {app_key}")
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            answer = json.load(response)
    except urllib.error.HTTPError as exc:
        sys.exit(f"upgrade check failed: the gateway answered {exc.code} {exc.read().decode()[:500]}")
    check(
        answer["choices"][0]["message"]["content"] == KEY,
        "the app's key gets an answer with the account's key",
    )


# ------------------------------------------------------------------ what there is


def _read(me: Browser, ws: str) -> dict[str, Any]:
    """Everything the pages show, by address."""
    found = {path: me.call("GET", path) for path in INSTALLATION}
    for path in WORKSPACE:
        found[path or "/"] = me.call("GET", ws + path)
        for more in ONE.get(path, ()):
            for item in found[path]:
                found[f"{path}/{item['id']}{more}"] = me.call("GET", f"{ws}{path}/{item['id']}{more}")
    return found


def _name(item: Any) -> str | None:
    """What an item of a list is known by, wherever in the list it stands."""
    if isinstance(item, dict):
        for name in ("id", "user_id", "target_id", "key", "name", "ref"):
            if item.get(name) is not None:
                return f"{item.get('kind', '')}{item[name]}"
    return None


GONE = "(gone)"


def _lost(before: Any, after: Any, where: str = "") -> list[str]:
    """What was there and is not, or is something else now."""
    if any(re.search(place, where) for place in MOVES):
        return []
    if isinstance(before, dict) and isinstance(after, dict):
        return [line for key in before for line in _lost(before[key], after.get(key, GONE), f"{where}.{key}")]
    if isinstance(before, list) and isinstance(after, list):
        names = [_name(item) for item in before]
        if not before or None in names or len(set(names)) < len(names):
            pairs = [(str(i), x, after[i] if i < len(after) else GONE) for i, x in enumerate(before)]
        else:
            there = {_name(item): item for item in after}
            pairs = [(str(n), x, there.get(n, GONE)) for n, x in zip(names, before, strict=True)]
        return [line for n, x, y in pairs for line in _lost(x, y, f"{where}[{n}]")]
    return [] if before == after else [f"{where}: {before!r} is {after!r} now"]


def _same(before: dict[str, Any], after: dict[str, Any], message: str) -> None:
    lost = sorted(line for page in before for line in _lost(before[page], after[page], page))
    check(not lost, message if not lost else "\n  ".join([f"not so: {message}", *lost]))


# ------------------------------------------------------------------ the older image


def seed() -> None:
    me, owner = Browser(), person("owner")
    token = Path("/data/setup-token").read_text().strip()
    me.call("POST", "/api/setup", {**owner, "setup_token": token, "workspace_name": "升级演练"})
    workspace = me.call("GET", "/api/workspaces")[0]["id"]
    ws = f"/api/workspaces/{workspace}"
    with vendor():
        state = _fill(me, ws)
        ask(state["app_key"])
    until(lambda: me.call("GET", f"{ws}/usage?days=30")["requests"] == 1, "the request is not in the usage")
    health = me.call("GET", "/api/health")
    state |= {"owner": owner, "workspace": workspace, "schema": health["schema_revision"]}
    state["shown"] = _read(me, ws)
    STATE.write_text(json.dumps(state))
    print(f"seeded {health['version']} on schema {state['schema']}")


def _fill(me: Browser, ws: str) -> dict[str, Any]:
    """Something of everything that people keep, made the way the pages make it."""

    def make(path: str, body: object = None, method: str = "POST") -> Any:
        return me.call(method, ws + path, body)

    mail = {"enabled": True, "host": "mail.invalid", "port": 465, "security": "ssl", "username": "upgrade",
            "password": "mail-upgrade-check", "from_address": "notice@example.test", "from_name": "升级演练",
            "site_url": "https://thingprism.example.test"}  # fmt: skip
    make("/mail", mail, "PUT")

    # accounts: keys of an own service and of a vendor, their environment, a second step
    proxy = make("/proxies", {"name": "升级演练的代理", "address": "http://u:p@proxy.invalid:8080"})
    backup = make("/proxies", {"name": "备用", "address": "socks5://spare.invalid:1080", "on_down": "pause"})
    make(
        f"/proxies/{proxy['id']}",
        {"on_down": "backup", "backup_id": backup["id"], "expires_on": "2099-12-31"},
        "PATCH",
    )
    make(
        "/proxy-settings",
        {"interval_minutes": 30, "quality_source": "proxycheck", "default_proxy_id": None},
        "PUT",
    )
    text = f"{VENDOR}/v1 {KEY} 升级演练的账号"
    [account] = make("/accounts/import", {"text": text})["created"]
    one = f"/accounts/{account['id']}"
    make(one, {"note": "备注", "tags": ["工作", "备用"], "color": "3", "expires_on": "2099-12-31"}, "PATCH")
    other = make("/accounts", {"provider": "openai", "name": "暂停的账号", "api_key": OTHER_KEY,
                               "base_url": f"{VENDOR}/v1", "tags": ["备用"]})  # fmt: skip
    make(f"/accounts/{other['id']}", {"proxy_id": proxy["id"], "paused": True}, "PATCH")
    make(f"/accounts/{other['id']}/environment", {"timezone": "Asia/Tokyo", "locale": "ja-JP"}, "PATCH")
    make(f"{one}/otp", {"secret": OTP}, "PUT")
    make("/account-settings", {"low_quota_percent": 15, "quota_refresh_minutes": 30}, "PUT")

    # a pool, the gateway and an app
    pool = {"name": "升级演练的号池", "use": "gateway", "account_ids": [account["id"], other["id"]]}
    pool = make("/pools", {**pool, "strategy": "order", "limit_week": 80})
    make("/gateway", {"enabled": True, "scope": "local"}, "PUT")
    app = {"name": "升级演练的应用", "pool_id": pool["id"], "monthly_token_limit": 1_000_000, "mcp": True}
    app = make("/gateway/apps", app)
    until(lambda: make("/gateway/models", method="GET"), "the gateway does not learn the model")
    make("/gateway/aliases", {"name": ALIAS, "alias_of": MODEL})

    # people: every role, a limit, what is shared with whom, somebody who has not come yet
    people = []
    for role in ("admin", "member", "viewer"):
        invitation = make("/invitations", {"role": role})
        people.append({**person(role), "role": role})
        Browser().call("POST", f"/api/invitations/{invitation['token']}/accept", people[-1])
    ids = {m["email"]: m["user_id"] for m in make("/members", method="GET")}
    member = people[1]
    make("/team/settings", {"at_limit": "stop", "member_tokens": 500_000}, "PUT")
    make(f"/team/members/{ids[member['email']]}/limit", {"own": True, "tokens": 70_000}, "PUT")
    for kind, thing in (("pool", pool), ("proxy", proxy)):
        share = {"kind": kind, "target_id": thing["id"], "user_id": ids[member["email"]], "shared": True}
        make("/team/shares", share, "PUT")
    make("/team/seats", {"provider": "codex", "name": "公司的席位", "places": 3})
    later = make("/invitations", {"role": "viewer", "note": "还没来的人"})
    theirs = Browser().sign_in(member)
    secret = theirs.call("POST", "/api/auth/mfa/totp", {"password": member["password"]})["secret"]
    codes = theirs.call("POST", "/api/auth/mfa/totp/confirm", {"code": one_time_code(secret)})["codes"]
    member |= {"recovery_codes": codes}

    # a computer of one's own, a tool of one's own and a window
    link = make("/devices/pairing")["link"]
    with computer("--join", link, "--yes"):
        device = until(lambda: next((d for d in make("/devices", method="GET") if d["online"]), None),
                       "the computer did not connect")  # fmt: skip
        tool = {"name": "我的工具", "command": "/bin/cat", "home_variable": "UPGRADE_CHECK_HOME"}
        tool = make(f"/devices/{device['id']}/custom-tools", tool)
        account_there = {"provider": tool["provider"], "method": "app", "device_id": device["id"]}
        signing_in = make("/sign-ins", {**account_there, "name": "我的工具的账号"})

        def signed_in() -> str | None:
            now = make(f"/sign-ins/{signing_in['id']}", method="GET")
            return now["account_id"] if now["state"] == "done" else None

        own = until(signed_in, "the account of an own tool is not there")
        window = {"name": "升级演练的窗口", "provider": tool["provider"], "account_id": own}
        make("/instances", {**window, "device_id": device["id"], "working_dir": "/data", "args": "--upgrade",
                            "start": False})  # fmt: skip
    make(f"/devices/{device['id']}", {"name": "我的电脑"}, "PATCH")
    make("/pools", {"name": "窗口的号池", "use": "launch", "provider": "codex", "on_low": "ask"})

    # skills, MCP servers and rules, what is said and where to, settings
    make("/toolkit", {"kind": "rule", "name": "规则", "text": "用中文回答。"})
    SKILL.mkdir()
    (SKILL / "SKILL.md").write_text("---\nname: upgrade\ndescription: 升级演练\n---\n做一次升级演练。\n")
    make("/toolkit", {"kind": "skill", "text": str(SKILL)})
    server = {"mcpServers": {"upgrade": {"command": "upgrade-mcp", "env": {"TOKEN": "mcp-upgrade-check"}}}}
    make("/toolkit", {"kind": "mcp", "text": json.dumps(server)})
    forward = {"place": "ntfy", "address": f"{VENDOR}/upgrade", "secret": KEY}
    forward = make("/forwards", forward)
    told = make("/announcements/manage", {"title": "升级演练的公告", "body": "今晚升级", "pinned": True})
    make(f"/announcements/{told['id']}/read")
    make("/notifications/preferences", {"quiet_in_front": False}, "PUT")
    make("/log-settings", {"keep_days": 60, "technical": "detailed"}, "PUT")
    me.call("PATCH", "/api/auth/me", {"display_name": "升级演练的人", "language": "en"})
    me.call("PUT", "/api/backups/settings", {"automatic": False})
    me.call("PUT", "/api/updates/settings", {"channel": "preview", "interval": "off"})
    me.call("POST", "/api/admin/signup-links", {"note": "给同事", "max_uses": 5, "days": 30})
    me.call("POST", "/api/admin/announcements", {"title": "整个安装的公告", "body": "今晚升级"})
    registration = {"mode": "invite", "approval_required": True, "email_verification": False}
    me.call("PUT", "/api/admin/system/registration", {**registration, "domains": ["example.test"]})
    plan = {"features": ["accounts", "gateway"], "max_accounts": 40, "max_members": 20}
    me.call("PUT", "/api/admin/workspace-defaults", plan)
    return {"people": people, "invitation": later["token"], "app_key": app["key"], "account": account["id"],
            "device": device["id"], "forward": forward["id"]}  # fmt: skip


def returned() -> None:
    state = json.loads(STATE.read_text())
    me = Browser().sign_in(state["owner"])
    check(
        me.call("GET", "/api/health")["schema_revision"] == state["schema"],
        "the older image runs on what was saved",
    )
    ws = f"/api/workspaces/{state['workspace']}"
    _same(state["shown"], _read(me, ws), "everything is back as it was")
    _use(me, ws, state)


# ------------------------------------------------------------------ in between


def _database() -> Any:
    from thingprism.core.config import Settings
    from thingprism.core.db import create_db_engine

    return create_db_engine(Settings().resolved_database_url)


def _rows() -> dict[str, int]:
    """Every table and how much is in it."""
    from sqlalchemy import inspect

    engine = _database()
    with engine.connect() as connection:
        return {
            name: connection.exec_driver_sql(f'SELECT count(*) FROM "{name}"').scalar_one()  # noqa: S608
            for name in sorted(inspect(connection).get_table_names())
        }


def _coming() -> str | None:
    """A table that the migrations are about to create. Making it is somewhere in the middle of them."""
    from thingprism.models import Base

    return max(Base.metadata.tables.keys() - _rows().keys(), default=None)


def _saved() -> list[str]:
    """What the server saved before an upgrade, newest last."""
    return sorted(p.name for p in Path("/data/backups").glob("[0-9]*Z-*.sqlite3"))


def kill() -> None:
    from sqlalchemy import event

    from thingprism import backup
    from thingprism.core.config import Settings

    engine, table = _database(), _coming()
    if table is None:
        print("the migrations create no table, so there is no middle to stop in")
        return

    def stop(_connection: Any, _cursor: Any, statement: str, *_rest: Any) -> None:
        if "CREATE TABLE" in statement and table in statement:
            os.kill(os.getpid(), signal.SIGKILL)

    event.listen(engine, "before_cursor_execute", stop)
    backup.upgrade(Settings(), engine)
    sys.exit("upgrade check failed: the migrations went through without being killed")


def block() -> None:
    state, table, rows = json.loads(STATE.read_text()), _coming(), _rows()
    STATE.write_text(json.dumps(state | {"blocked": table, "rows": rows}))
    with _database().connect() as connection:
        revision = connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar()
    check(revision == state["schema"], "killed half way, the database is as it was")
    if table is None:
        print("the migrations create no table, so nothing can be in their way")
        return
    with _database().begin() as connection:
        connection.exec_driver_sql(f'CREATE TABLE "{table}" (in_the_way INTEGER)')
    print(f"blocked: {table}")


def unblock() -> None:
    state = json.loads(STATE.read_text())
    check(len(_saved()) <= 2, "the attempts did not leave a backup each")
    with _database().begin() as connection:
        connection.exec_driver_sql(f'DROP TABLE "{state["blocked"]}"')
    check(_rows() == state["rows"], "the failed attempts changed nothing in the database")


# ------------------------------------------------------------------ the newer image


def verify() -> None:
    state = json.loads(STATE.read_text())
    health = Browser().call("GET", "/api/health")
    current = health["status"] == "ok" and health["schema_revision"] == health["schema_head"]
    check(current, f"schema {state['schema']} → {health['schema_revision']}")
    backups = _saved()
    if state["schema"] == health["schema_revision"]:
        check(not backups, "the schema did not change, so no backup was made")
    elif health["database"] == "sqlite":
        # Another one when the database was changed after a failed attempt (block, unblock).
        check(
            any(f"-{state['schema']}." in name for name in backups), "the database was saved before migrating"
        )
        check(len(backups) <= 3, "and not over and over")
    else:
        print("ok: PostgreSQL is saved by its operator (pg_dump)")

    rows = _rows()
    gone = {name for name in state["rows"].keys() - rows.keys() if name not in GONE_TABLES}
    check(not gone, f"no table is gone {sorted(gone) or ''}".strip())
    fewer = {n: f"{count} → {rows[n]}" for n, count in state["rows"].items() if n in rows and rows[n] < count}
    check(not fewer, f"no table has less in it {fewer or ''}".strip())

    me = Browser().sign_in(state["owner"])
    ws = f"/api/workspaces/{state['workspace']}"
    _same(state["shown"], _read(me, ws), "everything is there, field by field")
    _use(me, ws, state)

    late = person("late")
    Browser().call("POST", f"/api/invitations/{state['invitation']}/accept", late)
    roles = {m["email"]: m["role"] for m in me.call("GET", f"{ws}/members")}
    check(roles[late["email"]] == "viewer", "an invitation from before still lets somebody in")
    account = {"provider": "openai", "name": "升级后的账号", "api_key": KEY, "base_url": f"{VENDOR}/v1"}
    with vendor():
        made = me.call("POST", f"{ws}/accounts", account)
    pool = me.call(
        "POST", f"{ws}/pools", {"name": "升级后的号池", "use": "gateway", "account_ids": [made["id"]]}
    )
    app = me.call("POST", f"{ws}/gateway/apps", {"name": "升级后的应用", "pool_id": pool["id"]})
    apps = [a["id"] for a in me.call("GET", f"{ws}/gateway/apps")]
    check(app["id"] in apps, "an account, a pool and an app can be added")


def _use(me: Browser, ws: str, state: dict[str, Any]) -> None:
    """What was sealed, hashed or handed out before, used."""
    for one in state["people"]:
        mine = Browser().sign_in(one).call("GET", "/api/workspaces")
        second = ", with the second step" if "recovery_codes" in one else ""
        check([w["id"] for w in mine] == [state["workspace"]], f"the {one['role']} can sign in{second}")
    # Again when the clock moved on to the next code between the two.
    same = any(
        me.call("POST", f"{ws}/accounts/{state['account']}/otp/code")["code"] == one_time_code(OTP)
        for _ in range(2)
    )
    check(same, "the account's codes for the second step are right")
    before = me.call("GET", f"{ws}/usage?days=30")["requests"]
    with vendor():
        ask(state["app_key"])
        me.call("POST", f"{ws}/forwards/{state['forward']}/test")
        print("ok: notifications are forwarded with the right secret")
    until(
        lambda: me.call("GET", f"{ws}/usage?days=30")["requests"] == before + 1,
        "the request is not in the usage",
    )
    print("ok: and it is counted")

    def there() -> bool:
        return any(d["id"] == state["device"] and d["online"] for d in me.call("GET", f"{ws}/devices"))

    with computer():
        until(there, "the connected computer does not come back")
    print("ok: the connected computer comes back")


if __name__ == "__main__":
    {"seed": seed, "kill": kill, "block": block, "unblock": unblock, "verify": verify, "returned": returned}[
        sys.argv[1]
    ]()
