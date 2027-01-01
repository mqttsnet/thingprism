"""Exporting accounts into a locked file and importing them somewhere else (modules/transfer)."""

import base64
import json
import threading
import uuid
from typing import Any

import pytest

from thingprism.core.db import utcnow
from thingprism.integrations import bundle
from thingprism.integrations.bundle import Cost
from thingprism.integrations.proxies import ProxyError
from thingprism.integrations.proxies.device import CheckResult
from thingprism.integrations.proxies.exit import ExitInfo
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.models import Account
from thingprism.modules.environments import service as environment
from thingprism.modules.identity.models import User
from thingprism.modules.proxies.models import Proxy
from thingprism.modules.sharing.models import SeatPlan, Share
from thingprism.modules.transfer import comparing

from .conftest import MEMBER_PASSWORD, OWNER, add_member, login_as, login_owner
from .hub import GOOD_KEY, KEY_PROVIDER, OTHER_TOOL, TOOL, Hub

PASSWORD = "correct horse"
SINGAPORE = ExitInfo("203.0.113.88", "SG", "Singapore", "Home", "Asia/Singapore", "en-SG")
TOKYO = ExitInfo("198.51.100.7", "JP", "Tokyo", "Net", "Asia/Tokyo", "ja-JP")
OTP = "JBSWY3DPEHPK3PXP"


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(bundle, "Cost", lambda *a: Cost(*a) if a else Cost(1024, 1, 1))


def exits(hub: Hub, *answers: ExitInfo | ProxyError) -> list[Any]:
    """What the proxies answer when they are asked, in this order; the last one again and again."""
    asked: list[Any] = []
    left = list(answers)

    def probe(endpoint: Any, *_a: Any, **_k: Any) -> CheckResult:
        asked.append(endpoint)
        found = left.pop(0) if len(left) > 1 else left[0]
        if isinstance(found, ProxyError):
            return CheckResult(None, found, {}, None)
        return CheckResult(38, None, {}, found)

    hub.app.state.proxy_monitor.probe = probe
    return asked


def proxy(hub: Hub, name: str = "新加坡", exit: ExitInfo | None = SINGAPORE, **more: Any) -> str:
    """A proxy that is there and was checked."""
    exits(hub, exit or ProxyError("proxy_unreachable", "连不上"))
    data = {"name": name, "kind": "socks5", "host": "sg.example.com", "port": 1080, "username": "me"}
    out = hub.call("POST", "/proxies", status=201, json={**data, "password": "proxy-secret-1", **more})
    return out["id"]


def export(hub: Hub, *ids: Any, password: str = PASSWORD) -> str:
    body = {"ids": [str(i) for i in ids], "password": password, "my_password": OWNER["password"]}
    response = hub.call("POST", "/transfer/export", json=body)
    assert response.headers["cache-control"] == "no-store"
    assert ".tpx" in response.headers["content-disposition"]
    return base64.b64encode(response.content).decode()


def content(file: str) -> dict[str, Any]:
    return json.loads(bundle.read(base64.b64decode(file), PASSWORD).content)


def rewritten(file: str, change: Any) -> str:
    """The file as somebody might have written it who knows the password."""
    data = content(file)
    change(data)
    return base64.b64encode(bundle.write(bundle.create(PASSWORD), json.dumps(data).encode())).decode()


def everything_gone(hub: Hub) -> None:
    """The same workspace stands for the other computer, once it is empty."""
    with hub.session() as session:
        for model in (Account, Proxy):
            for row in session.query(model):
                session.delete(row)
    for pool in hub.call("GET", "/pools"):
        hub.call("DELETE", f"/pools/{pool['id']}", status=204)


def bring(hub: Hub, file: str, *keys: str, status: int = 200, **more: Any) -> Any:
    chosen = [{"key": k, "if_here": more.pop("if_here", "skip")} for k in keys]
    body = {"file": file, "password": PASSWORD, "accounts": chosen, **more}
    return hub.call("POST", "/transfer/import", status=status, json=body)


# ---------------------------------------------------------------- there and back


def test_an_account_is_the_same_on_the_other_side(hub: Hub) -> None:
    here = hub.computer("家里的 Mac mini")
    way = proxy(hub)
    account = hub.account(
        "海外", computer=here, email="Abroad@example.com", identity_key="person-1", plan="Plus",
        proxy_id=uuid.UUID(way), timezone="Asia/Singapore", locale="en-SG", note="别关",
    )  # fmt: skip
    hub.call("PATCH", f"/accounts/{account}", json={"tags": ["重要"], "color": "h210", "cli_timezone": True})
    hub.call("PUT", f"/accounts/{account}/otp", json={"secret": OTP})
    before = accounts.otp_secret(hub.app.state.secret_box, hub.row(account))
    file = export(hub, account)

    preview = hub.call("POST", "/transfer/preview", json={"file": file, "password": PASSWORD})
    assert preview["computer"] == "家里的 Mac mini"
    [one] = preview["accounts"]
    assert (one["name"], one["provider"], one["here"]) == ("海外", TOOL, str(account))
    assert one["proxy"]["exit"]["ip"] == "203.0.113.88" and one["proxy"]["here"] == way
    assert (one["timezone"], one["locale"]) == ("Asia/Singapore", "en-SG")
    assert [login["sign_in"] for login in one["logins"]] == ["needed"]

    everything_gone(hub)
    asked = exits(hub, SINGAPORE)
    done = bring(hub, file, "a1")
    assert (len(done["added"]), done["updated"], done["skipped"], done["proxies_added"]) == (1, [], [], 1)
    assert done["to_sign_in"] == done["added"]

    out = hub.call("GET", f"/accounts/{done['added'][0]}")
    assert (out["name"], out["color"], out["tags"], out["note"]) == ("海外", "h210", ["重要"], "别关")
    assert (out["timezone"], out["locale"], out["cli_timezone"]) == ("Asia/Singapore", "en-SG", True)
    assert (out["email"], out["plan"], out["device_id"]) == ("Abroad@example.com", "Plus", str(here.id))
    assert (out["status"], out["status_reason"]["code"]) == ("needs_login", "never_signed_in")
    assert out["is_default"] is True
    after = accounts.otp_secret(hub.app.state.secret_box, hub.row(out["id"]))
    assert before is not None and after == before
    [saved] = hub.call("GET", "/proxies")
    assert (saved["name"], saved["host"], saved["username"]) == ("新加坡", "sg.example.com", "me")
    assert out["proxy_id"] == saved["id"]
    assert asked[0].password == "proxy-secret-1"
    actions = [e["action"] for e in hub.call("GET", "/audit")["items"]]
    assert "account.imported" in actions and "account.exported" in actions
    assert "account.login_lost" not in actions, "nothing was lost"
    inbox = hub.client.get("/api/notifications").text
    assert "重新登录" not in inbox


def test_api_keys_pools_and_backups_come_along(hub: Hub) -> None:
    hub.serve_keys()
    backup = proxy(hub, "备用", port=1081)
    main = proxy(hub, on_down="backup", backup_id=backup)
    first = hub.account("公司 A", provider=KEY_PROVIDER, proxy_id=uuid.UUID(main))
    second = hub.account("公司 B", provider=KEY_PROVIDER)
    for account, key in ((first, GOOD_KEY), (second, GOOD_KEY + "-2")):
        hub.call("PATCH", f"/accounts/{account}", json={"api_key": key})
    pool = {"name": "公司", "use": "gateway", "strategy": "turn", "on_low": "auto", "limit_week": 9}
    made = hub.call("POST", "/pools", status=201, json={**pool, "account_ids": [str(first), str(second)]})
    members = [{"account_id": str(second), "backup": True}, {"account_id": str(first), "limit_five_hour": 30}]
    hub.call("PUT", f"/pools/{made['id']}/members", json=members)
    file = export(hub, first, second)
    assert GOOD_KEY not in base64.b64decode(file).decode("latin-1")

    everything_gone(hub)
    exits(hub, SINGAPORE)
    done = bring(hub, file, "a1", "a2")
    assert (len(done["added"]), done["to_sign_in"], done["not_in_pool"]) == (2, [], [])
    ways = {p["name"]: p for p in hub.call("GET", "/proxies")}
    assert ways["新加坡"]["on_down"] == "backup" and ways["新加坡"]["backup_id"] == ways["备用"]["id"]
    out = {a["id"]: a for a in hub.call("GET", "/accounts")}
    assert [out[i]["key_hint"] for i in done["added"]] == ["…cdef", "…ef-2"]
    assert {out[i]["status"] for i in done["added"]} == {"unknown"}, "tried in the background"
    [again] = hub.call("GET", "/pools")
    assert (again["name"], again["strategy"], again["on_low"], again["limit_week"]) == (
        "公司",
        "turn",
        "auto",
        9,
    )
    told = [(out[m["account_id"]]["name"], m["backup"], m["limit_five_hour"]) for m in again["members"]]
    assert told == [("公司 A", False, 30), ("公司 B", True, None)]


def test_typed_names_of_models_come_along(hub: Hub) -> None:
    """Without them nobody could choose a model of a service that gives no list."""
    hub.serve_keys()
    relay = hub.account("中转", provider="custom", base_url="https://relay.example.com/v1")
    hub.call("PATCH", f"/accounts/{relay}", json={"api_key": GOOD_KEY, "models": ["maker/my-model", "two"]})
    other = hub.account("公司", provider=KEY_PROVIDER)
    hub.call("PATCH", f"/accounts/{other}", json={"api_key": GOOD_KEY + "-2"})
    file = export(hub, relay, other)
    logins = {a["name"]: a["logins"][0] for a in content(file)["accounts"]}
    assert logins["中转"]["models"] == ["maker/my-model", "two"]

    hub.call("PATCH", f"/accounts/{relay}", json={"models": ["three"]})
    bring(hub, file, "a1", if_here="replace")
    assert _typed(hub, relay) == ["maker/my-model", "two"]
    bring(hub, rewritten(file, _without_models), "a1", if_here="replace")
    assert _typed(hub, relay) == ["maker/my-model", "two"], "a file from before says nothing about them"

    everything_gone(hub)
    done = bring(hub, file, "a1", "a2")
    there = {a["name"]: a["id"] for a in hub.call("GET", "/accounts") if a["id"] in done["added"]}
    assert _typed(hub, there["中转"]) == ["maker/my-model", "two"] and _typed(hub, there["公司"]) == []
    offered = {m["name"] for m in hub.call("GET", "/gateway/models")}
    assert {"my-model", "two"} <= offered


def _typed(hub: Hub, account: Any) -> list[str]:
    return hub.call("GET", f"/accounts/{account}/models")["typed"]


def _without_models(data: dict[str, Any]) -> None:
    for account in data["accounts"]:
        for login in account["logins"]:
            del login["models"]


def test_a_tool_that_works_with_a_key_is_signed_in_by_its_own_program(hub: Hub) -> None:
    computer = hub.computer()
    account = hub.account("按量", computer=computer)
    with hub.session() as session:
        session.get_one(Account, account).login_method = "api_key"
    hub.call("PATCH", f"/accounts/{account}", json={"api_key": GOOD_KEY})
    file = export(hub, account)
    everything_gone(hub)
    computer.commands()
    done = bring(hub, file, "a1")
    assert done["to_sign_in"] == []
    command = computer.command("sign_in")
    assert command.payload["method"] == "api_key" and command.payload["account"]["api_key"] == GOOD_KEY


def test_without_a_computer_it_is_signed_in_later(hub: Hub) -> None:
    file = export(hub, hub.account())
    everything_gone(hub)
    done = bring(hub, file, "a1")
    out = hub.call("GET", f"/accounts/{done['added'][0]}")
    assert out["device_id"] is None and out["status"] == "needs_login"


def test_the_sign_in_of_the_tools_own_directory_does_not_exist_here(hub: Hub) -> None:
    computer = hub.computer()
    account = hub.account(computer=computer)
    with hub.session() as session:
        session.get_one(Account, account).login_method = "existing"
    file = export(hub, account)
    everything_gone(hub)
    done = bring(hub, file, "a1")
    assert hub.row(done["added"][0]).login_method != "existing"


# ---------------------------------------------------------------- the same account is here


@pytest.mark.parametrize("by", ["key", "identity", "email"])
def test_the_same_account_is_recognised(hub: Hub, by: str) -> None:
    if by == "key":
        hub.serve_keys()
        account = hub.account(provider=KEY_PROVIDER)
        hub.call("PATCH", f"/accounts/{account}", json={"api_key": GOOD_KEY})
    else:
        person = "person-1" if by == "identity" else None
        account = hub.account(email="me@example.com", identity_key=person)
    hub.account("别人", email="other@example.com", identity_key="person-2")
    hub.account("别的工具", provider=OTHER_TOOL, email="me@example.com")
    file = export(hub, account)
    with hub.session() as session:
        row = session.get_one(Account, account)
        row.email = "ME@example.com" if by == "email" else None if by == "key" else "moved@example.com"
    [one] = hub.call("POST", "/transfer/preview", json={"file": file, "password": PASSWORD})["accounts"]
    assert (one["here"], one["here_name"]) == (str(account), "工作")


def test_two_workspaces_of_one_address_stay_two(hub: Hub) -> None:
    mine = hub.account("个人", email="me@example.com", identity_key="p1.w1")
    company = hub.account("公司", email="me@example.com", identity_key="p1.w2", vendor_workspace="某某公司")
    file = export(hub, mine, company)

    def here() -> dict[str, str | None]:
        found = hub.call("POST", "/transfer/preview", json={"file": file, "password": PASSWORD})
        return {a["name"]: a["here_name"] for a in found["accounts"]}

    assert here() == {"个人": "个人", "公司": "公司"}
    added = [i for key in ("a1", "a2") for i in bring(hub, file, key, if_here="both")["added"]]
    names = {hub.row(uuid.UUID(i)).name: hub.row(uuid.UUID(i)).vendor_workspace for i in added}
    assert names == {"个人 2": None, "公司 2": "某某公司"}, "the name that tells them apart comes along"
    for one in added:
        hub.call("DELETE", f"/accounts/{one}", status=204)
    with hub.session() as session:
        session.get_one(Account, mine).identity_key = "p1"
        session.delete(session.get_one(Account, company))
    assert here() == {"个人": None, "公司": None}, "which of the two it is cannot be told"


def test_skip_replace_or_keep_both(hub: Hub) -> None:
    computer = hub.computer()
    account = hub.account("海外", computer=computer, identity_key="person-1", note="来自文件")
    file = export(hub, account)
    here = proxy(hub)
    hub.call("PATCH", f"/accounts/{account}", json={"name": "改过", "note": "这里的", "proxy_id": here})

    done = bring(hub, file, "a1")
    assert done["added"] == [] and [s["reason"]["code"] for s in done["skipped"]] == ["transfer_here_already"]
    assert hub.row(account).name == "改过"

    done = bring(hub, file, "a1", if_here="replace")
    assert (done["added"], done["updated"]) == ([], [str(account)])
    row = hub.row(account)
    assert (row.name, row.note, row.status) == ("海外", "来自文件", "ok"), "its sign-in stays"
    assert str(row.proxy_id) == here, "nobody loses a proxy because the file has none"

    done = bring(hub, file, "a1", if_here="both")
    out = hub.call("GET", f"/accounts/{done['added'][0]}")
    assert out["name"] == "海外 2" and out["id"] != str(account)


def test_a_pool_of_the_same_name_is_joined_and_who_does_not_fit_is_named(hub: Hub) -> None:
    computer = hub.computer()
    account = hub.account("海外", computer=computer, identity_key="person-1")
    pool = {"name": "主力", "provider": TOOL, "account_ids": [str(account)]}
    hub.call("POST", "/pools", status=201, json=pool)
    file = export(hub, account)
    done = bring(hub, file, "a1", if_here="both")
    assert done["not_in_pool"] == ["海外"], "one account of a vendor counts once in a pool"
    [same] = hub.call("GET", "/pools")
    assert [m["account_id"] for m in same["members"]] == [str(account)]


# ---------------------------------------------------------------- before and here


def test_the_check_puts_before_and_here_side_by_side(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    before = {
        "system": "macOS 27", "browser": "Chrome 159", "webgl_renderer": "Apple M4",
        "webgl_hash": "A17C04D2", "canvas_hash": "91B2E6F0", "at": utcnow(),
    }  # fmt: skip
    monkeypatch.setattr(environment, "seen", lambda *_a: before)
    account = hub.account(proxy_id=uuid.UUID(proxy(hub)))
    chosen = hub.account("指定", timezone="Europe/Berlin", locale="de-DE")
    file = export(hub, account, chosen)
    monkeypatch.setattr(
        environment, "seen",
        lambda *_a: {**before, "webgl_renderer": "Apple M6", "webgl_hash": "E3D7DF6E", "canvas_hash": None},
    )  # fmt: skip
    asked = exits(hub, SINGAPORE)
    body = {"file": file, "password": PASSWORD, "accounts": ["a1", "a2"]}
    one, two = hub.call("POST", "/transfer/check", json=body)

    assert len(asked) == 1 and asked[0].password == "proxy-secret-1"
    assert (one["exit_verdict"], one["latency_ms"], one["country_changed"]) == ("same", 38, False)
    assert {r["item"]: r["verdict"] for r in one["rows"]} == {
        "timezone": "same", "locale": "same", "system": "same", "browser": "same",
        "webgl": "different", "canvas": "unknown",
    }  # fmt: skip
    webgl = next(r for r in one["rows"] if r["item"] == "webgl")
    assert (webgl["before"], webgl["here"]) == ("Apple M4 · A17C04D2", "Apple M6 · E3D7DF6E")
    assert (two["direct"], two["exit_verdict"], two["exit_here"]) == (True, "unknown", None)
    assert two["rows"][0] == {
        "item": "timezone", "before": "Europe/Berlin", "here": "Europe/Berlin", "verdict": "same",
    }  # fmt: skip


def test_another_proxy_changes_the_place(hub: Hub) -> None:
    account = hub.account(proxy_id=uuid.UUID(proxy(hub)))
    file = export(hub, account)
    other = proxy(hub, "东京", TOKYO, host="jp.example.com")
    asked = exits(hub, SINGAPORE)
    body = {"file": file, "password": PASSWORD, "accounts": ["a1"], "proxy": other}
    [one] = hub.call("POST", "/transfer/check", json=body)
    assert asked == [], "its last check is known"
    assert (one["exit_verdict"], one["country_changed"]) == ("changed", True)
    assert one["exit_here"]["city"] == "Tokyo"
    assert [(r["here"], r["verdict"]) for r in one["rows"][:2]] == [
        ("Asia/Tokyo", "changed"),
        ("ja-JP", "changed"),
    ]
    everything_after = bring(hub, file, "a1", if_here="both", proxy=other)
    assert everything_after["proxies_added"] == 0
    assert str(hub.row(everything_after["added"][0]).proxy_id) == other


def test_a_proxy_that_does_not_work_from_here(hub: Hub) -> None:
    local = proxy(hub, "本机", host="127.0.0.1", port=7890)
    first, second = hub.account(proxy_id=uuid.UUID(proxy(hub))), hub.account(proxy_id=uuid.UUID(local))
    file = export(hub, first, second)
    asked = exits(hub, ProxyError("proxy_unreachable", "连不上代理"))
    body = {"file": file, "password": PASSWORD, "accounts": ["a1", "a2"]}
    one, two = hub.call("POST", "/transfer/check", json=body)
    assert (one["problem"]["code"], one["exit_here"], one["exit_verdict"]) == (
        "proxy_unreachable",
        None,
        "unknown",
    )
    assert two["problem"]["code"] == "transfer_proxy_local"
    assert len(asked) == 1, "a program of the other computer is not looked for on this one"


def test_nobody_waits_for_a_proxy_that_never_answers(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    file = export(hub, hub.account(proxy_id=uuid.UUID(proxy(hub))))
    monkeypatch.setattr(comparing, "PATIENCE", 0.05)
    answer = threading.Event()
    hub.app.state.proxy_monitor.probe = lambda *_a, **_k: answer.wait(5)
    [one] = hub.call("POST", "/transfer/check", json={"file": file, "password": PASSWORD, "accounts": ["a1"]})
    answer.set()
    assert one["problem"]["code"] == "proxy_timeout"


# ---------------------------------------------------------------- what is refused


def test_every_way_a_file_can_be_wrong_has_its_reason(hub: Hub) -> None:
    file = export(hub, hub.account())
    raw = base64.b64decode(file)

    def why(data: str, password: str = PASSWORD) -> str:
        return hub.refused("POST", "/transfer/preview", json={"file": data, "password": password})["code"]

    assert why(file, "wrong horse") == "bundle_password_wrong"
    assert why(base64.b64encode(raw[:-20]).decode()) == "bundle_damaged"
    assert why("no base64!") == "bundle_not_ours"
    assert why(base64.b64encode(b"PK a zip").decode()) == "bundle_not_ours"
    assert why(base64.b64encode(raw[:8] + b"\x07" + raw[9:]).decode()) == "bundle_newer"
    assert why(rewritten(file, lambda d: d.update(version=2))) == "bundle_newer"
    error = hub.refused("POST", "/transfer/import", json={
        "file": file, "password": "wrong horse", "accounts": [{"key": "a1"}],
    })  # fmt: skip
    assert error["code"] == "bundle_password_wrong" and error["trace_id"]
    short = {"ids": [str(hub.account())], "password": "short", "my_password": OWNER["password"]}
    assert hub.refused("POST", "/transfer/export", json=short)["code"] == "bundle_password_length"


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["accounts"][0].update(proxy="p9"),
        lambda d: d["accounts"][0].update(name=""),
        lambda d: d["accounts"][0].update(note="x" * 501),
        lambda d: d["accounts"][0].update(color="red"),
        lambda d: d["accounts"][0]["logins"].append(d["accounts"][0]["logins"][0]),
        lambda d: d["accounts"][0]["logins"][0].update(sign_in=1),
        lambda d: d["accounts"].extend([d["accounts"][0]] * 2),
        lambda d: d.update(proxies=[{"key": "p1", "name": "x", "kind": "socks5", "host": "a b", "port": 1}]),
        lambda d: d.update(proxies=[{"key": "p1", "name": "x", "kind": "ftp", "host": "a", "port": 1}]),
        lambda d: d["made"].update(at="2026-12-27T10:00:00"),
    ],
)
def test_content_somebody_made_up(hub: Hub, change: Any) -> None:
    file = rewritten(export(hub, hub.account()), change)
    body = {"file": file, "password": PASSWORD}
    assert hub.refused("POST", "/transfer/preview", json=body)["code"] == "bundle_damaged"


def test_one_that_cannot_be_added_does_not_stop_the_others(hub: Hub) -> None:
    file = export(hub, hub.account("甲"), hub.account("乙"), hub.account("丙"))

    def change(data: dict[str, Any]) -> None:
        data["accounts"][0]["logins"][0]["provider"] = "of-tomorrow"
        data["accounts"][1]["otp"] = "otpauth://totp/?secret=1"
        data["accounts"][2]["environment"] = {"timezone": "Mars/Base", "locale": {"no": "text"}}

    everything_gone(hub)
    file = rewritten(file, change)
    [one, _, _] = hub.call("POST", "/transfer/preview", json={"file": file, "password": PASSWORD})["accounts"]
    assert one["problem"]["code"] == "provider_missing"
    done = bring(hub, file, "a1", "a2", "a3")
    assert [(s["name"], s["reason"]["code"]) for s in done["skipped"]] == [
        ("甲", "provider_missing"),
        ("乙", "otp_invalid"),
    ]
    assert [a["name"] for a in hub.call("GET", "/accounts")] == ["丙"]
    assert hub.call("GET", f"/accounts/{done['added'][0]}")["timezone"] is None


def test_only_who_may_and_only_what_is_theirs(hub: Hub) -> None:
    account = hub.account()
    file = export(hub, account)
    add_member(hub.app, hub.workspace_id, "member@example.com", "member")
    login_as(hub.client, "member@example.com")
    body = {"file": file, "password": PASSWORD}
    for path, data in (
        ("export", {"ids": [str(account)], "password": PASSWORD, "my_password": OWNER["password"]}),
        ("preview", body),
        ("check", {**body, "accounts": ["a1"]}),
        ("import", {**body, "accounts": [{"key": "a1"}]}),
    ):
        assert hub.refused("POST", f"/transfer/{path}", json=data)["status"] == 403

    login_owner(hub.client)
    with hub.session() as session:
        owner_id = session.query(User).filter_by(email="owner@example.com").one().id
    computer = hub.computer("我的", owner_id=owner_id, embedded=False)
    private = hub.account("私人", computer=computer, owner_id=owner_id)
    add_member(hub.app, hub.workspace_id, "boss@example.com", "owner")
    login_as(hub.client, "boss@example.com")
    mine = {"ids": [str(private)], "password": PASSWORD, "my_password": MEMBER_PASSWORD}
    error = hub.refused("POST", "/transfer/export", json=mine)
    assert error["code"] == "account_not_found", "another person's login is not there at all"
    gone = {"ids": [str(uuid.uuid4())], "password": PASSWORD, "my_password": MEMBER_PASSWORD}
    assert hub.refused("POST", "/transfer/export", json=gone)["code"] == "account_not_found"


def test_a_seat_stays_with_the_team(hub: Hub) -> None:
    account = hub.account("公司的席位", computer=hub.computer())
    with hub.session() as session:
        plan = SeatPlan(workspace_id=hub.ws, name="Team", provider=TOOL, places=3)
        session.add(plan)
        session.flush()
        owner_id = session.query(User).filter_by(email="owner@example.com").one().id
        share = Share(workspace_id=hub.ws, user_id=owner_id, kind="seat", seat_plan_id=plan.id)
        share.account_id = account
        session.add(share)
    body = {"ids": [str(account)], "password": PASSWORD, "my_password": OWNER["password"]}
    error = hub.refused("POST", "/transfer/export", json=body)
    assert error["code"] == "transfer_seat" and error["params"] == {"name": "公司的席位"}


def test_keys_leave_only_with_ones_own_password(hub: Hub) -> None:
    """A browser that was left signed in is not enough to take every key along."""
    body = {"ids": [str(hub.account())], "password": PASSWORD}
    assert hub.refused("POST", "/transfer/export", json=body)["status"] == 422
    wrong = {**body, "my_password": "not my password"}
    assert hub.refused("POST", "/transfer/export", json=wrong)["code"] == "wrong_password"


def test_only_owners_export_and_the_log_names_the_accounts(hub: Hub) -> None:
    hub.serve_keys()
    account = hub.account("公司", provider=KEY_PROVIDER)
    hub.call("PATCH", f"/accounts/{account}", json={"api_key": GOOD_KEY})
    file = export(hub, account, hub.account("海外"))
    export(hub, hub.account("第三个"))
    entries = [e for e in hub.call("GET", "/audit")["items"] if e["action"] == "account.exported"]
    assert [e["details"] for e in entries] == [
        {"locked": True, "count": 1, "accounts": ["第三个"], "keys": False},
        {"locked": True, "count": 2, "accounts": ["公司", "海外"], "keys": True},
    ]
    assert entries[1]["target_label"] == "公司、海外" and entries[1]["actor_name"] == "Owner"

    add_member(hub.app, hub.workspace_id, "boss@example.com", "admin")
    login_as(hub.client, "boss@example.com")
    body = {"ids": [str(account)], "password": PASSWORD, "my_password": OWNER["password"]}
    assert hub.refused("POST", "/transfer/export", json=body)["status"] == 403
    hub.call("POST", "/transfer/preview", json={"file": file, "password": PASSWORD})


def test_no_secret_reaches_the_log(hub: Hub) -> None:
    hub.serve_keys()
    account = hub.account(provider=KEY_PROVIDER, proxy_id=uuid.UUID(proxy(hub)))
    hub.call("PATCH", f"/accounts/{account}", json={"api_key": GOOD_KEY})
    hub.call("PUT", f"/accounts/{account}/otp", json={"secret": OTP})
    file = export(hub, account)
    everything_gone(hub)
    bring(hub, rewritten(file, lambda d: d["accounts"][0].update(otp="otpauth://totp/?secret=1")), "a1")
    bring(hub, file, "a1")
    hub.app.state.log_keeper.flush()
    told = (
        json.dumps(hub.call("GET", "/logs?limit=200"), ensure_ascii=False)
        + hub.client.get(f"/api/workspaces/{hub.workspace_id}/audit").text
    )
    assert "导入账号" in told
    for secret in (PASSWORD, "proxy-secret-1", GOOD_KEY, OTP):
        assert secret not in told
