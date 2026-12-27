"""Run inside the containers by scripts/upgrade.sh, which says in which order.

    seed      an older image: set it up and leave something of everything behind
    kill      the newer image: its migrations, killed half way as by a power cut
    block     put something in the way of its migrations
    unblock   take it away again
    verify    the newer image, on the same data: who and what is there, and can it be written to
    returned  the older image, on what was saved before the upgrade: is everything back

Up to 0.0.x ThingPrism was another product, for writing and publishing. Its people, their passwords,
their workspaces, invitations and mail servers come along; what they wrote does not. ``seed``
therefore speaks the older API, whichever parts of it the image has, and ``verify`` speaks today's.

Uses the public HTTP API and the standard library; ``block`` and the look at the tables also what is
in the image. What was seeded is kept in the data volume (``/data/upgrade-check.json``) so the next
container can compare. Nothing is sent to a real service: the addresses end in ``.invalid``, which no
name server knows.
"""

import http.cookiejar
import json
import os
import secrets
import signal
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

BASE = "http://127.0.0.1:8736"
STATE = Path("/data/upgrade-check.json")
KEY = "sk-upgrade-check-0001"
PNG = b"\x89PNG\r\n\x1a\n" + b"upgrade-check" + b"\x00" * 64
CLEARED_BY = "0025"
"""The migration that removes what belonged to writing and publishing."""
WORK = "升级前的作品"
OLD_TABLES = {"works", "documents", "revisions", "assets", "platform_accounts", "ai_providers"}
ROLES = {"operator": "member", "editor": "member"}
"""What became of the roles of the old product. The others kept their names."""


class Browser:
    """One person's browser: signed in with cookies, writing with the CSRF header."""

    def __init__(self) -> None:
        self._jar = http.cookiejar.CookieJar()
        self._opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self._jar))

    def call(self, method: str, path: str, body: object = None, *, raw: bytes | None = None) -> Any:
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        request = urllib.request.Request(BASE + path, data=data, method=method)
        request.add_header("content-type", "application/octet-stream" if raw is not None else "application/json")
        csrf = next((c.value for c in self._jar if c.name == "tp_csrf"), None)
        if csrf:
            request.add_header("x-csrf-token", csrf)
        with self._opener.open(request, timeout=30) as response:
            payload = response.read()
            if response.headers.get_content_type() == "application/json":
                return json.loads(payload) if payload else None
            return payload

    def offered(self, path: str) -> bool:
        """Whether this image has that part of the API."""
        try:
            return not isinstance(self.call("GET", path), bytes)
        except urllib.error.HTTPError as exc:
            if exc.code in (404, 405):
                return False
            raise

    def sign_in(self, person: dict[str, str]) -> "Browser":
        self.call("POST", "/api/auth/login", {"email": person["email"], "password": person["password"]})
        return self


def check(condition: bool, message: str) -> None:
    if not condition:
        sys.exit(f"upgrade check failed: {message}")
    print(f"ok: {message}")


def person(name: str) -> dict[str, str]:
    return {
        "email": f"{name}-{secrets.token_hex(4)}@example.test",
        "password": secrets.token_urlsafe(16),
        "display_name": f"升级演练 {name}",
    }


# ------------------------------------------------------------------ the older image


def seed() -> None:
    me, owner = Browser(), person("owner")
    token = Path("/data/setup-token").read_text().strip()
    me.call("POST", "/api/setup", {**owner, "setup_token": token})
    workspace = me.call("GET", "/api/workspaces")[0]
    ws = f"/api/workspaces/{workspace['id']}"
    state: dict[str, Any] = {
        "owner": owner,
        "workspace": {"id": workspace["id"], "name": workspace["name"]},
        "schema": me.call("GET", "/api/health")["schema_revision"],
        "members": [],
        "invitation": None,
        "mail": None,
        "old": None,
        "hub": None,
    }
    if me.offered(f"{ws}/invitations"):
        for role in ("admin", "editor" if me.offered(f"{ws}/works") else "member", "viewer"):
            invitation = me.call("POST", f"{ws}/invitations", {"role": role})
            member = person(role)
            Browser().call("POST", f"/api/invitations/{invitation['token']}/accept", member)
            state["members"].append({**member, "role": role})
        # Still on its way to somebody when the upgrade happens.
        state["invitation"] = me.call("POST", f"{ws}/invitations", {"role": "viewer"})["token"]
    if me.offered(f"{ws}/mail"):
        mail = {
            "enabled": True,
            "host": "mail.invalid",
            "port": 465,
            "security": "ssl",
            "username": "upgrade",
            "password": "mail-upgrade-check",
            "from_address": "notice@example.test",
            "from_name": "升级演练",
            "site_url": "https://thingprism.example.test",
        }
        me.call("PUT", f"{ws}/mail", mail)
        state["mail"] = {k: v for k, v in mail.items() if k != "password"}
    if me.offered(f"{ws}/works"):
        state["old"] = _write(me, ws)
    if me.offered(f"{ws}/pools"):
        state["hub"] = _fill(me, ws)
    STATE.write_text(json.dumps(state))
    print(f"seeded on schema {state['schema']}")


def _write(me: Browser, ws: str) -> dict[str, str]:
    """What the old product was for: a work with a picture and a revision, and a model's key."""
    asset = me.call("POST", f"{ws}/assets?filename=upgrade.png", raw=PNG)
    work = me.call("POST", f"{ws}/works", {"title": WORK})
    master = next(d for d in work["documents"] if d["kind"] == "master")
    body = {
        "type": "doc",
        "content": [
            {"type": "paragraph", "content": [{"type": "text", "text": "升级前写下的一段话。"}]},
            {"type": "figure", "attrs": {"assetId": asset["id"], "caption": "升级前的图片"}},
        ],
    }
    me.call("POST", f"{ws}/documents/{master['id']}/revisions", {"title": WORK, "body": body, "draft_version": 1})
    provider = {"name": "旧模型", "base_url": "https://model.invalid/v1", "model": "m", "api_key": KEY}
    made = me.call("POST", f"{ws}/ai/providers", provider)
    return {"work": work["id"], "document": master["id"], "asset": asset["id"], "key_hint": made["key_hint"]}


def returned() -> None:
    state = json.loads(STATE.read_text())
    me = Browser().sign_in(state["owner"])
    ws = f"/api/workspaces/{state['workspace']['id']}"
    check(me.call("GET", "/api/health")["schema_revision"] == state["schema"], "the older image runs on what was saved")
    if old := state["old"]:
        check(me.call("GET", f"{ws}/works/{old['work']}")["title"] == WORK, "the work is back")
        revisions = me.call("GET", f"{ws}/documents/{old['document']}/revisions")
        check([r["number"] for r in revisions] == [1], "with its revision")
        check(me.call("GET", f"{ws}/assets/{old['asset']}/content") == PNG, "and its picture, byte for byte")
        hints = [p["key_hint"] for p in me.call("GET", f"{ws}/ai/providers")]
        check(hints == [old["key_hint"]], "and the sealed key of the model")
    for member in state["members"]:
        Browser().sign_in(member)
    print("ok: everybody can sign in")


# ------------------------------------------------------------------ in between


def _database() -> Any:
    from thingprism.core.config import Settings
    from thingprism.core.db import create_db_engine

    return create_db_engine(Settings().resolved_database_url)


def _tables() -> set[str]:
    from sqlalchemy import inspect

    return set(inspect(_database()).get_table_names())


def _coming() -> str | None:
    """A table that the migrations are about to create. Making it is somewhere in the middle of them."""
    from thingprism.models import Base

    return max(Base.metadata.tables.keys() - _tables(), default=None)


def _saved() -> list[str]:
    """What the server saved before an upgrade, newest last."""
    names = (p.name for p in Path("/data/backups").glob("[0-9]*Z-*"))
    return sorted(name for name in names if name.endswith((".sqlite3", ".tar.gz")))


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
    table = _coming()
    if table is None:
        print("the migrations create no table, so nothing can be in their way")
        return
    state = json.loads(STATE.read_text())
    before = sorted(_tables())
    with _database().connect() as connection:
        revision = connection.exec_driver_sql("SELECT version_num FROM alembic_version").scalar()
    check(revision == state["schema"], "killed half way, the database is as it was")
    with _database().begin() as connection:
        connection.exec_driver_sql(f'CREATE TABLE "{table}" (in_the_way INTEGER)')
    STATE.write_text(json.dumps(state | {"blocked": table, "tables": before}))
    print(f"blocked: {table}")


def unblock() -> None:
    state = json.loads(STATE.read_text())
    check(len(_saved()) <= 2, "the attempts did not leave a backup each")
    with _database().begin() as connection:
        connection.exec_driver_sql(f'DROP TABLE "{state["blocked"]}"')
    check(sorted(_tables()) == state["tables"], "the failed attempts changed nothing in the database")


# ------------------------------------------------------------------ the newer image


def verify() -> None:
    state = json.loads(STATE.read_text())
    health = Browser().call("GET", "/api/health")
    current = health["status"] == "ok" and health["schema_revision"] == health["schema_head"]
    check(current, f"schema {state['schema']} → {health['schema_revision']}")
    backups = _saved()
    if state["schema"] == health["schema_revision"]:
        check(not backups, "the schema did not change, so no backup was made")
    elif health["database"] == "sqlite" or state["schema"] < CLEARED_BY:
        # Another one when the database was changed after a failed attempt (block, unblock).
        check(any(f"-{state['schema']}." in name for name in backups), "the database was saved before migrating")
        check(len(backups) <= 3, "and not over and over")
    else:
        print("ok: PostgreSQL is saved by its operator (pg_dump): no upgrade since 0.1 removes anything")

    me = Browser().sign_in(state["owner"])
    print("ok: the old password still works")
    _verify_notice(me, state, backups)
    [workspace] = me.call("GET", "/api/workspaces")
    kept = {k: workspace[k] for k in ("id", "name")}
    check(kept == state["workspace"] and workspace["role"] == "owner", "the workspace and its owner are there")
    ws = f"/api/workspaces/{state['workspace']['id']}"
    _verify_people(me, ws, state)
    if state["hub"]:
        _verify_hub(me, ws, state["hub"])
    else:
        check(not OLD_TABLES & _tables(), "what belonged to writing and publishing is gone")
        for area in ("accounts", "pools", "proxies", "instances"):
            check(me.call("GET", f"{ws}/{area}") == [], f"{area}: open and empty")
        _verify_hub(me, ws, _fill(me, ws))
    check(me.call("GET", f"{ws}/usage?days=30")["requests"] == 0, "usage can be read")
    done = {e["action"] for e in me.call("GET", f"{ws}/audit")["items"]}
    check("pool.created" in done, "what was done is on record")


def _verify_notice(me: Browser, state: dict[str, Any], backups: list[str]) -> None:
    """Whoever is updated by itself finds another product. The administrator is told once what it is and
    where the old content went."""
    path = "/api/backups/earlier-version"
    if not me.offered(path):
        return
    notice = me.call("GET", path)
    if state["schema"] >= CLEARED_BY:
        check(notice is None, "nothing was removed, so there is nothing to tell")
        return
    check(notice is not None and Path(notice["backup"]).name == backups[-1], "the administrator is told where the backup is")
    me.call("POST", f"{path}/told")
    check(me.call("GET", path) is None, "and told once")


def _verify_people(me: Browser, ws: str, state: dict[str, Any]) -> None:
    roles = {m["email"]: m["role"] for m in me.call("GET", f"{ws}/members")}
    for member in state["members"]:
        role = ROLES.get(member["role"], member["role"])
        check(roles.get(member["email"]) == role, f"{member['role']} is {role} now")
        mine = Browser().sign_in(member).call("GET", "/api/workspaces")
        check([w["id"] for w in mine] == [state["workspace"]["id"]], "and can sign in")
    if state["invitation"]:
        late = person("late")
        Browser().call("POST", f"/api/invitations/{state['invitation']}/accept", late)
        roles = {m["email"]: m["role"] for m in me.call("GET", f"{ws}/members")}
        check(roles[late["email"]] == "viewer", "an invitation from before still lets somebody in")
    if state["mail"]:
        mail = me.call("GET", f"{ws}/mail")
        check({k: mail[k] for k in state["mail"]} == state["mail"] and mail["password_set"], "the mail server is kept")


def _fill(me: Browser, ws: str) -> dict[str, Any]:
    """Accounts, a pool and a proxy, across the tables of today's product."""
    text = f"https://relay.invalid/v1 {KEY} 升级演练的账号"
    [account] = me.call("POST", f"{ws}/accounts/import", {"text": text})["created"]
    pool = {"name": "升级演练的号池", "use": "gateway", "account_ids": [account["id"]]}
    pool = me.call("POST", f"{ws}/pools", pool)
    proxy = me.call("POST", f"{ws}/proxies", {"name": "升级演练的代理", "address": "http://u:p@proxy.invalid:8080"})
    return {"account": account["id"], "key_hint": account["key_hint"], "pool": pool["id"], "proxy": proxy["id"]}


def _verify_hub(me: Browser, ws: str, hub: dict[str, Any]) -> None:
    account = me.call("GET", f"{ws}/accounts/{hub['account']}")
    check((account["name"], account["key_hint"]) == ("升级演练的账号", hub["key_hint"]), "an account with its key")
    members = me.call("GET", f"{ws}/pools/{hub['pool']}")["members"]
    check([m["account_id"] for m in members] == [hub["account"]], "in a pool")
    check(me.call("GET", f"{ws}/proxies/{hub['proxy']}")["username"] == "u", "and a proxy")


if __name__ == "__main__":
    {"seed": seed, "kill": kill, "block": block, "unblock": unblock, "verify": verify, "returned": returned}[sys.argv[1]]()
