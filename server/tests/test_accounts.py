"""The list of accounts (modules/accounts): changing, batches, import and export, one-time codes,
the default, resting after errors, who may use what, and actions of a provider."""

import csv
import io
import json
import uuid
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select

from thingprism.core.db import utcnow
from thingprism.core.errors import Conflict
from thingprism.core.reasons import reason
from thingprism.integrations.llm import UpstreamFailure
from thingprism.integrations.providers.base import Action, ActionResult, LoginMethod
from thingprism.integrations.providers.registry import registry
from thingprism.integrations.web import AddressRule
from thingprism.modules.accounts import otp, service, sign_ins, transfer
from thingprism.modules.accounts.cooldown import ErrorKind, rest
from thingprism.modules.accounts.schemas import AccountStatus
from thingprism.modules.logs.models import LogEventRow
from thingprism.modules.workspace import service as workspace

from .conftest import add_member, login_as
from .hub import BAD_KEY, GOOD_KEY, KEY_PROVIDER, OTHER_TOOL, TOOL, Hub

NOW = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)


def ids(result: list[dict[str, Any]]) -> list[str]:
    return [a["id"] for a in result]


# ---------------------------------------------------------------- the list and changes


def test_what_is_given_changes_and_the_rest_stays(hub: Hub) -> None:
    account = hub.account(note="旧备注", plan="Pro")
    path = f"/accounts/{account}"

    out = hub.call(
        "PATCH", path, json={"name": " 主力 ", "tags": ["重要", "", "重要"], "expires_on": "2027-01-31"}
    )

    assert (out["name"], out["tags"], out["expires_on"]) == ("主力", ["重要"], "2027-01-31")
    assert (out["note"], out["plan"], out["timezone"]) == ("旧备注", "Pro", None)
    out = hub.call("PATCH", path, json={"timezone": "America/New_York", "locale": "en-US", "plan": None})
    assert (out["timezone"], out["locale"], out["plan"]) == ("America/New_York", "en-US", None)
    assert out["environment_note"]["code"] == "env_region_changed"
    assert hub.call("PATCH", path, json={"timezone": None})["timezone"] is None
    assert hub.refused("PATCH", path, json={"timezone": "Mars/Base"})["status"] == 422
    assert (
        hub.call("PATCH", path, json={"share": {"skills": True, "mcp": False, "history": True}})["share"][
            "mcp"
        ]
        is False
    )
    fields = [e["details"].get("fields") for e in hub.call("GET", "/audit")["items"]]
    assert ["expires_on", "name", "tags"] in fields, "recorded by name, never with values"


def test_unknown_quota_is_null_and_stays_so(hub: Hub) -> None:
    account = hub.account()
    out = hub.call("GET", f"/accounts/{account}")
    assert out["quota"] is None and out["cooldown_until"] is None
    hub.quota(account, 40, None)
    [window] = hub.call("GET", f"/accounts/{account}")["quota"]["windows"]
    assert (window["kind"], window["remaining"]) == ("five_hour", 40)


def test_the_list_can_be_kept_to_one_use(hub: Hub) -> None:
    work, key = hub.account(), hub.account("公司", provider=KEY_PROVIDER)
    assert ids(hub.call("GET", "/accounts?use=work")) == [str(work)]
    assert ids(hub.call("GET", "/accounts?use=gateway")) == [str(key)]
    assert hub.call("GET", "/accounts?use=chat") == []


def test_one_default_per_tool(hub: Hub) -> None:
    first, second, other = hub.account("甲"), hub.account("乙"), hub.account("丙", provider=OTHER_TOOL)
    for account in (first, other, second):
        assert hub.call("POST", f"/accounts/{account}/default")["is_default"] is True
    chosen = {a["id"]: a["is_default"] for a in hub.call("GET", "/accounts")}
    assert chosen == {str(first): False, str(second): True, str(other): True}
    key = hub.account("公司", provider=KEY_PROVIDER)
    assert hub.refused("POST", f"/accounts/{key}/default")["code"] == "default_not_possible"


def test_removing_an_account_removes_its_sign_in_too(hub: Hub) -> None:
    computer = hub.computer()
    account = hub.account(computer=computer)
    hub.call("DELETE", f"/accounts/{account}", status=204)
    assert computer.command("forget_account").payload["account_id"] == str(account)
    assert hub.refused("DELETE", f"/accounts/{account}")["code"] == "account_not_found"
    original = hub.account(computer=computer)
    hub.with_session(lambda s: setattr(service.get(s, hub.ws, original), "login_method", "existing"))
    hub.call("DELETE", f"/accounts/{original}", status=204)
    assert computer.commands() == [], "the tool's own sign-in is not ours to remove"


def test_the_limit_counts_accounts_and_not_logins(hub: Hub) -> None:
    hub.serve_keys()
    first = hub.account()
    with hub.session() as session:
        row = service.get(session, hub.ws, first)
        ctx = workspace.context(session, hub.ws, *_owner(session, hub))
        what: Any = {"method": LoginMethod.API_KEY, "proxy_id": None, "belongs_to": row}
        service.add(session, ctx, service.provider(KEY_PROVIDER), **what)
    plan = {"features": ["accounts", "gateway"], "max_accounts": 2}
    hub.client.put(f"/api/admin/workspaces/{hub.workspace_id}/plan", json=plan)
    body = {"provider": KEY_PROVIDER, "api_key": GOOD_KEY}
    hub.call("POST", "/accounts", status=201, json=body)
    refused = hub.refused("POST", "/accounts", json=body)
    assert (refused["status"], refused["code"], refused["params"]) == (409, "account_limit", {"limit": 2})


def _owner(session: Any, hub: Hub) -> tuple[Any, Any]:
    [(user_id, role)] = workspace.member_ids(session, hub.ws).items()
    from thingprism.modules.identity import service as identity

    return identity.users_by_id(session, [user_id])[user_id], role


# ---------------------------------------------------------------- many at once


def test_a_batch_does_what_it_can_and_says_what_it_cannot(hub: Hub) -> None:
    first, second = hub.account("甲"), hub.account("乙")
    gone = str(uuid.uuid4())

    result = hub.call(
        "POST", "/accounts/batch", json={"ids": [str(first), gone, str(second)], "action": "pause"}
    )

    assert result["done"] == [str(first), str(second)]
    assert [(s["id"], s["reason"]["code"]) for s in result["skipped"]] == [(gone, "account_not_found")]
    assert {a["status"] for a in hub.call("GET", "/accounts")} == {"paused"}
    both = [str(first), str(second)]
    hub.call("POST", "/accounts/batch", json={"ids": both, "action": "resume"})
    assert {a["status"] for a in hub.call("GET", "/accounts")} == {"ok"}, "back to what it was"
    hub.call("POST", "/accounts/batch", json={"ids": both, "action": "add_tag", "value": "重要"})
    hub.call("POST", "/accounts/batch", json={"ids": [str(second)], "action": "remove_tag", "value": "重要"})
    assert (hub.row(first).tags, hub.row(second).tags) == (["重要"], [])
    hub.call("POST", "/accounts/batch", json={"ids": both, "action": "delete"})
    assert hub.call("GET", "/accounts") == []


# ---------------------------------------------------------------- import and export

PASTED = f"""# 我的 Key
{KEY_PROVIDER} 公司 {GOOD_KEY}
https://relay.example.com/v1, sk-relay-0123456789abcdef, 中转
sk-alone-0123456789abcdef
{TOOL} sk-tool-0123456789abcdef
{KEY_PROVIDER} 只有名字
{KEY_PROVIDER} 又一次 {GOOD_KEY}
"""


def test_keys_are_read_from_pasted_lines(hub: Hub) -> None:
    result = hub.call("POST", "/accounts/import", json={"text": PASTED})

    made = [(a["name"], a["provider"], a["base_url"], a["status"]) for a in result["created"]]
    assert made == [
        ("公司", KEY_PROVIDER, None, "unknown"),
        ("中转", "custom", "https://relay.example.com/v1", "unknown"),
    ]
    assert [(s["line"], s["reason"]["code"]) for s in result["skipped"]] == [
        (4, "import_unknown_provider"),
        (5, "import_needs_sign_in"),
        (6, "import_no_key"),
        (7, "import_twice"),
    ]
    assert GOOD_KEY not in json.dumps(result)


def test_the_export_has_no_secret_and_can_be_read_again(hub: Hub) -> None:
    hub.serve_keys()
    body = {
        "provider": KEY_PROVIDER,
        "api_key": GOOD_KEY,
        "name": "=1+1",
        "tags": ["a", "b"],
        "note": "备注,有逗号",
    }
    created = hub.call("POST", "/accounts", status=201, json=body)
    hub.call("PUT", f"/accounts/{created['id']}/otp", json={"secret": "JBSWY3DPEHPK3PXP"})
    hub.account("工作", email="chen@example.com")

    text = hub.call("GET", "/accounts/export").text

    assert GOOD_KEY not in text and "JBSWY3DPEHPK3PXP" not in text
    [first, second] = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    assert (first["name"], first["tags"], first["note"]) == ("'=1+1", "a;b", "备注,有逗号")
    assert (second["provider"], second["email"], second["api_key"]) == (TOOL, "chen@example.com", "")
    # The same file can be read back; the keys have to be filled in by hand.
    rows = transfer.read(text, registry.all())
    assert [(r.name, r.problem and r.problem.code) for r in rows] == [
        ("=1+1", "import_no_key"),
        ("工作", "import_needs_sign_in"),
    ]


# ---------------------------------------------------------------- one-time codes


def test_codes_are_those_of_rfc_6238() -> None:
    secret = otp.parse("GEZD GNBV GY3T QOJQ GEZD GNBV GY3T QOJQ")
    eight = otp.parse("otpauth://totp/x?secret=GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ&digits=8")
    assert otp.code(eight, 59) == ("94287082", 1)
    assert otp.code(eight, 1111111109) == ("07081804", 1)
    assert otp.code(eight, 20000000000)[0] == "65353130"
    assert otp.code(secret, 59)[0] == "287082"
    long = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQGEZA"
    sha256 = otp.parse(f"otpauth://totp/x?secret={long}&digits=8&algorithm=SHA256&period=30")
    assert otp.code(sha256, 59)[0] == "46119246"
    assert otp.Otp.load(sha256.dump()) == sha256


@pytest.mark.parametrize(
    "text",
    [
        "1234567890",
        "短",
        "otpauth://hotp/x?secret=GEZDGNBVGY3TQOJQ",
        "otpauth://totp/x?digits=6",
        "otpauth://totp/x?secret=GEZDGNBVGY3TQOJQ&digits=x",
    ],
)
def test_secrets_that_make_no_code_are_refused(text: str) -> None:
    with pytest.raises(otp.InvalidOtp):
        otp.parse(text)


def test_an_accounts_code_is_shown_and_its_secret_never(hub: Hub) -> None:
    account = hub.account()
    assert hub.refused("POST", f"/accounts/{account}/otp/code")["code"] == "otp_missing"
    saved = hub.call("PUT", f"/accounts/{account}/otp", json={"secret": "JBSW Y3DP EHPK 3PXP"})
    assert saved["has_otp"] is True and "JBSW" not in json.dumps(saved)
    response = hub.call("POST", f"/accounts/{account}/otp/code")
    assert len(response["code"]) == 6 and 1 <= response["seconds_left"] <= 30
    sealed = hub.row(account).otp_sealed
    assert sealed and "JBSW" not in sealed
    add_member(hub.app, hub.workspace_id, "viewer@example.com", "viewer")
    assert hub.call("DELETE", f"/accounts/{account}/otp")["has_otp"] is False
    login_as(hub.client, "viewer@example.com")
    assert hub.refused("POST", f"/accounts/{account}/otp/code")["code"] == "permission_denied"


# ---------------------------------------------------------------- whether an account can be used


def why(hub: Hub, account: uuid.UUID) -> str | None:
    found = hub.with_session(lambda s: service.usable(s, hub.ws, account))
    return found.code if found else None


def test_what_stands_in_the_way_of_an_account(hub: Hub) -> None:
    account = hub.account()
    assert why(hub, account) is None, "unknown quota does not stand in the way"
    hub.quota(account, 0, 50)
    assert why(hub, account) == "used_up"
    hub.quota(account, 50, 50)
    hub.call("PATCH", f"/accounts/{account}", json={"expires_on": str(date.today() - timedelta(days=2))})
    assert why(hub, account) == "subscription_ended"
    hub.call("PATCH", f"/accounts/{account}", json={"expires_on": None, "paused": True})
    assert why(hub, account) == "account_paused"
    hub.call("PATCH", f"/accounts/{account}", json={"paused": False})
    signed_out = AccountStatus.NEEDS_LOGIN, reason("needs_login")
    hub.with_session(lambda s: service.set_status(s, service.get(s, hub.ws, account), *signed_out))
    assert why(hub, account) == "needs_login"
    notes = hub.call("GET", "/notifications?category=sign_in_needed")["items"]
    codes = [(n["category"], n["title_reason"]["code"]) for n in notes]
    assert ("sign_in_needed", "note_sign_in_needed") in codes
    assert ("sign_in_needed", "note_account_expired") in codes


@pytest.mark.parametrize(
    ("kind", "streak", "more", "seconds"),
    [
        (ErrorKind.RATE_LIMITED, 1, {"retry_after": timedelta(seconds=1)}, 5),
        (ErrorKind.RATE_LIMITED, 1, {"retry_after": timedelta(seconds=90)}, 90),
        (ErrorKind.QUOTA_EXHAUSTED, 1, {"resets_at": NOW + timedelta(hours=2)}, 7200),
        (ErrorKind.QUOTA_EXHAUSTED, 1, {}, 60),
        (ErrorKind.QUOTA_EXHAUSTED, 3, {}, 240),
        (ErrorKind.QUOTA_EXHAUSTED, 900, {}, 1800),
        (ErrorKind.TOO_MANY_PARALLEL, 9, {}, None),
        (ErrorKind.FORBIDDEN, 1, {}, 1800),
        (ErrorKind.UPSTREAM_ERROR, 2, {}, None),
        (ErrorKind.UPSTREAM_ERROR, 3, {}, 30),
        (ErrorKind.UPSTREAM_ERROR, 4, {}, 60),
        (ErrorKind.UPSTREAM_ERROR, 50, {}, 300),
        (ErrorKind.UNAUTHORIZED, 1, {}, None),
    ],
)
def test_how_long_an_account_rests(
    kind: ErrorKind, streak: int, more: dict[str, Any], seconds: int | None
) -> None:
    result = rest(kind, streak, NOW, **more)
    assert result.until == (NOW + timedelta(seconds=seconds) if seconds is not None else None)
    assert result.signed_out is (kind == ErrorKind.UNAUTHORIZED)


def test_errors_are_counted_in_a_row_and_per_model(hub: Hub) -> None:
    account = hub.account("公司", provider=KEY_PROVIDER)
    now = utcnow()

    def fail(kind: str, model: str = "big") -> datetime | None:
        return hub.with_session(lambda s: service.failed(s, account, model, kind, now))

    assert [fail("upstream_error"), fail("upstream_error")] == [None, None]
    assert fail("upstream_error") == now + timedelta(seconds=30)
    assert fail("rate_limited") == now + timedelta(seconds=60), "another kind starts counting afresh"
    assert fail("upstream_error", "small") is None, "one model's trouble is not the other's"
    assert why(hub, account) is None, "the account as a whole still works"
    hub.with_session(lambda s: service.succeeded(s, account, "big"))
    assert fail("upstream_error") is None
    assert fail("unauthorized") is None and why(hub, account) == "key_rejected"


def test_an_account_that_rests_for_one_model_says_which(hub: Hub) -> None:
    """It works for all others, so its state stays as it is."""
    account = hub.account("公司", provider=KEY_PROVIDER)
    hub.with_session(lambda s: service.failed(s, account, "big", "rate_limited", utcnow()))
    out = hub.call("GET", f"/accounts/{account}")
    assert (out["status"], out["cooldown_until"]) == ("ok", None)
    assert [(m["model"], m["reason"]["code"]) for m in out["resting_models"]] == [("big", "rate_limited")]
    hub.app.state.log_keeper.flush()
    with hub.session() as session:
        [said] = session.scalars(select(LogEventRow.text).where(LogEventRow.code.like("account.%resting")))
    assert said == "「公司」的 big 先休息一会儿", "the log does not say that the account itself rests"

    hub.with_session(lambda s: service.succeeded(s, account, "big"))
    assert hub.call("GET", f"/accounts/{account}")["resting_models"] == []


def test_a_key_that_can_no_longer_be_opened_is_said_so(hub: Hub) -> None:
    account = hub.account("公司", provider=KEY_PROVIDER, secret_sealed="broken")
    box = hub.app.state.secret_box
    with pytest.raises(Conflict) as error:
        hub.with_session(lambda s: service.secret(s, box, account))
    assert error.value.code == "key_unreadable"


def test_refresh_tries_the_key_or_asks_the_computer(hub: Hub) -> None:
    hub.serve_keys()
    created = hub.call("POST", "/accounts", status=201, json={"provider": KEY_PROVIDER, "api_key": GOOD_KEY})
    hub.call("PATCH", f"/accounts/{created['id']}", json={"api_key": BAD_KEY})
    out = hub.call("POST", f"/accounts/{created['id']}/refresh")
    assert (out["status"], out["status_reason"]["code"]) == ("needs_login", "try_key_refused")

    computer = hub.computer()
    account = hub.account(computer=computer)
    hub.call("POST", f"/accounts/{account}/refresh")
    command = computer.command("quota")
    reading = {
        "windows": [{"kind": "week", "remaining": 62}],
        "source": "cli",
        "observed_at": utcnow().isoformat(),
    }
    computer.answer(command, **reading, plan="Pro")
    out = hub.call("GET", f"/accounts/{account}")
    assert out["quota"]["windows"][0]["remaining"] == 62 and out["plan"] == "Pro"


# ---------------------------------------------------------------- people


def test_what_each_role_may_do(hub: Hub) -> None:
    account = hub.account()
    for role in ("member", "viewer"):
        add_member(hub.app, hub.workspace_id, f"{role}@example.com", role)
        login_as(hub.client, f"{role}@example.com")
        assert hub.call("GET", f"/accounts/{account}")["name"] == "工作"
        assert hub.refused("PATCH", f"/accounts/{account}", json={"name": "x"})["code"] == "permission_denied"
        assert hub.refused("DELETE", f"/accounts/{account}")["code"] == "permission_denied"
        assert hub.refused("GET", "/accounts/export")["code"] == "permission_denied"
        body = {"provider": TOOL, "method": "browser"}
        assert hub.refused("POST", "/sign-ins", json=body)["code"] == "permission_denied"


def test_members_look_after_their_own_sign_ins(hub: Hub) -> None:
    """Nobody else can see them, so nobody else could rename one, pause it or give it another proxy."""
    shared = hub.account("Team key", provider=KEY_PROVIDER)
    for role in ("member", "viewer"):
        add_member(hub.app, hub.workspace_id, f"{role}@example.com", role)
        login_as(hub.client, f"{role}@example.com")
        user_id = uuid.UUID(hub.client.get("/api/auth/me").json()["id"])
        here = hub.computer(role, owner_id=user_id, embedded=False)
        mine = hub.account("Mine", computer=here, owner_id=user_id)
        path, ids = f"/accounts/{mine}", [str(mine), str(shared)]
        secret = {"secret": "JBSWY3DPEHPK3PXP"}
        asked: list[tuple[str, str, Any]] = [
            ("PATCH", path, {"name": "Renamed"}),
            ("PUT", f"{path}/otp", secret),
            ("POST", f"{path}/otp/code", None),
            ("DELETE", f"{path}/otp", None),
            ("POST", f"{path}/refresh", None),
        ]
        if role == "viewer":
            for method, address, body in [*asked, ("DELETE", path, None)]:
                assert hub.refused(method, address, json=body)["code"] == "permission_denied", address
            refused = hub.refused("POST", "/accounts/batch", json={"ids": ids, "action": "pause"})
            assert refused["code"] == "permission_denied"
            continue
        for method, address, body in asked:
            hub.call(method, address, json=body)
        for method, address, body in asked:  # the workspace's own are for admins, as before
            refused = hub.refused(method, address.replace(str(mine), str(shared)), json=body)
            assert refused["code"] == "permission_denied", address
        done = hub.call("POST", "/accounts/batch", json={"ids": ids, "action": "pause"})
        assert done["done"] == [str(mine)]
        assert [(s["id"], s["reason"]["code"]) for s in done["skipped"]] == [
            (str(shared), "permission_denied")
        ]
        assert hub.row(mine).paused and hub.row(mine).name == "Renamed" and not hub.row(shared).paused
        for manage in (("POST", f"{path}/default"), ("GET", "/accounts/export")):
            assert hub.refused(*manage)["code"] == "permission_denied"
        hub.call("DELETE", path, status=204)


def test_another_workspace_sees_nothing(hub: Hub) -> None:
    account = hub.account()
    hub.client.post(
        "/api/admin/users",
        json={"email": "other@example.com", "display_name": "O", "password": "member long password"},
    )
    login_as(hub.client, "other@example.com")
    theirs = hub.client.get("/api/workspaces").json()[0]["id"]
    assert hub.client.get(f"/api/workspaces/{theirs}/accounts/{account}").status_code == 404
    assert hub.client.get(f"/api/workspaces/{hub.workspace_id}/accounts").status_code == 404


# ---------------------------------------------------------------- what only one provider can do


def test_actions_are_passed_on_and_their_end_is_told(hub: Hub) -> None:
    here = Action(
        name="here", label="就地", run=lambda c: ActionResult(ok=True, data={"n": 1}), where="server"
    )
    there = Action(name="there", label="在电脑上", run=lambda c: ActionResult(ok=True), risk="high")
    found = registry.get(TOOL)
    assert found is not None
    object.__setattr__(found, "actions", (here, there))
    try:
        computer = hub.computer()
        account = hub.account(computer=computer)
        path = f"/accounts/{account}/actions"
        assert [(a["name"], a["risk"]) for a in hub.call("GET", path)] == [("here", "low"), ("there", "high")]
        done = hub.call("POST", f"{path}/here", json={})
        assert (done["state"], done["result"]) == ("done", {"n": 1})
        running = hub.call("POST", f"{path}/there", json={"arguments": {"x": 1}})
        assert running["state"] == "running"
        command = computer.command("action")
        assert (command.payload["name"], command.payload["arguments"]) == ("there", {"x": 1})
        assert command.trace_id == running["trace_id"]
        computer.answer(command, ok=False, reason={"code": "tool_timeout", "text": "没有回应"})
        assert hub.refused("POST", f"{path}/nothing", json={})["code"] == "action_not_found"
        assert hub.call("GET", f"/accounts/{hub.account('公司', provider=KEY_PROVIDER)}/actions") == []
    finally:
        object.__setattr__(found, "actions", ())


# ---------------------------------------------------------------- the default proxy


def test_new_accounts_get_the_default_proxy_unless_told_otherwise(hub: Hub) -> None:
    hub.serve_keys()
    made = []
    for host in ("jp1.proxy.example", "jp2.proxy.example"):
        body = {"kind": "http", "host": host, "port": 8080, "name": host}
        made.append(hub.call("POST", "/proxies", status=201, json=body)["id"])
    default, other = made
    hub.call("PUT", "/proxy-settings", json={"default_proxy_id": default})
    hub.computer()
    body = {"provider": TOOL, "method": "browser"}

    def proxy_of(**more: Any) -> str | None:
        begun = hub.call("POST", "/sign-ins", status=201, json={**body, **more})
        found = hub.row(begun["account_id"]).proxy_id
        return str(found) if found else None

    assert proxy_of() == default, "said nothing"
    assert proxy_of(proxy_id=other) == other
    assert proxy_of(proxy_id=None) is None, "said: none"
    text = "https://relay.example.com/v1 sk-relay-0123456789abcdef"
    [imported] = hub.call("POST", "/accounts/import", json={"text": text})["created"]
    assert imported["proxy_id"] == default


def test_whether_a_provider_is_in_use(hub: Hub) -> None:
    asked = service._DeviceAccounts()

    def used(provider: str) -> bool:
        return hub.with_session(lambda s: asked.uses_provider(s, hub.ws, provider))

    hub.account(draft=True)
    assert used(TOOL) is False, "a sign-in that has not worked yet does not count"
    hub.account()
    assert (used(TOOL), used(OTHER_TOOL)) == (True, False)


# ---------------------------------------------------------------- colours


def test_every_account_has_a_colour_of_its_own_as_long_as_there_are_any(hub: Hub) -> None:
    hub.serve_keys()

    def add(**more: Any) -> dict[str, Any]:
        body = {"provider": KEY_PROVIDER, "api_key": GOOD_KEY, **more}
        return hub.call("POST", "/accounts", status=201, json=body)

    made = [add() for _ in range(9)]
    assert [a["color"] for a in made] == [*"12345678", "1"]
    hub.call("DELETE", f"/accounts/{made[4]['id']}", status=204)
    assert add()["color"] == "5", "the one that is free again"
    assert add(color="h210")["color"] == "h210"
    changed = hub.call("PATCH", f"/accounts/{made[0]['id']}", json={"color": "h359"})
    assert (changed["color"], changed["name"]) == ("h359", made[0]["name"])
    kept = hub.call("PATCH", f"/accounts/{made[0]['id']}", json={"color": None})
    assert kept["color"] == "h359", "never without one"


@pytest.mark.parametrize("color", ["0", "9", "h360", "h-1", "h01", "#ff0000", "red", ""])
def test_what_is_no_colour(hub: Hub, color: str) -> None:
    account = hub.account()
    assert hub.refused("PATCH", f"/accounts/{account}", json={"color": color})["status"] == 422


def test_all_logins_of_an_account_have_its_colour(hub: Hub) -> None:
    hub.serve_keys()
    first = hub.account(color="h42")
    body = {"provider": KEY_PROVIDER, "method": "api_key", "api_key": GOOD_KEY, "account_id": str(first)}
    second = hub.call("POST", "/sign-ins", status=201, json=body)["account_id"]
    assert hub.row(second).color == "h42"
    hub.call("PATCH", f"/accounts/{second}", json={"color": "3"})
    assert (hub.row(first).color, hub.row(second).color) == ("3", "3")


# ---------------------------------------------------------------- where a key goes


@pytest.mark.parametrize(
    "url", ["http://api.example.com/v1", "api.example.com", "https://u:p@api.example.com", "ftp://x"]
)
def test_a_key_does_not_go_over_the_internet_unencrypted(hub: Hub, url: str) -> None:
    hub.serve_keys()
    body = {"provider": "custom", "api_key": GOOD_KEY, "base_url": url}
    assert hub.refused("POST", "/accounts", json=body)["code"] == "base_url_invalid"
    signing = {"provider": "custom", "method": "api_key", "api_key": GOOD_KEY, "base_url": url}
    assert hub.refused("POST", "/sign-ins", json=signing)["code"] == "base_url_invalid"
    assert hub.asked == [] and hub.call("GET", "/accounts") == []


def test_an_import_skips_addresses_that_are_not_safe(hub: Hub) -> None:
    text = f"http://api.example.com/v1 {GOOD_KEY}\nhttp://192.168.1.5:11434/v1 {GOOD_KEY}-2"
    result = hub.call("POST", "/accounts/import", json={"text": text})
    assert [a["base_url"] for a in result["created"]] == ["http://192.168.1.5:11434/v1"]
    assert [(s["line"], s["reason"]["code"]) for s in result["skipped"]] == [(1, "base_url_invalid")]


def test_a_key_goes_only_to_the_address_it_was_entered_for(hub: Hub) -> None:
    hub.serve_keys()
    body = {"provider": "custom", "api_key": GOOD_KEY, "base_url": "https://relay.example.com/v1"}
    path = f"/accounts/{hub.call('POST', '/accounts', status=201, json=body)['id']}"
    moved = {"base_url": "https://somewhere-else.example.com/v1"}
    assert hub.refused("PATCH", path, json=moved)["code"] == "base_url_needs_key"
    assert hub.refused("PATCH", path, json={"base_url": None})["code"] == "base_url_needs_key"
    assert hub.call("GET", path)["base_url"] == body["base_url"]
    same_host = {"base_url": "https://relay.example.com/v2/"}
    assert hub.call("PATCH", path, json=same_host)["base_url"] == "https://relay.example.com/v2"
    out = hub.call("PATCH", path, json={**moved, "api_key": f"{GOOD_KEY}-new"})
    assert out["base_url"] == moved["base_url"]


def test_a_shared_server_does_not_knock_in_its_own_network(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    """Whoever may add accounts could otherwise find out what answers next to the server. The rule itself
    is tested with the addresses; here it is that every try of a key asks it."""
    asked: list[AddressRule] = []

    def check(*_: Any, addresses: AddressRule, **__: Any) -> UpstreamFailure:
        asked.append(addresses)
        return UpstreamFailure("address_refused")

    monkeypatch.setattr(sign_ins, "check_key", check)
    state = hub.app.state
    state.outbound = replace(state.outbound, addresses=AddressRule(own_network=False))
    body = {"provider": "custom", "api_key": GOOD_KEY, "base_url": "http://192.168.1.5:11434/v1"}

    assert hub.refused("POST", "/accounts", json=body)["code"] == "upstream_address_refused"
    account = hub.account("本地模型", provider="custom", base_url=body["base_url"])
    keep = lambda s: service.keep_key(state.secret_box, service.get(s, hub.ws, account), GOOD_KEY)  # noqa: E731
    hub.with_session(keep)
    assert hub.refused("POST", f"/accounts/{account}/refresh")["code"] == "upstream_address_refused"

    assert hub.row(account).status == "ok", "that says nothing about the key"
    assert asked == [state.outbound.addresses] * 2
