"""Signing accounts in (modules/accounts/sign_ins.py): the state machine, what a computer is sent and
what it reports, API keys that are tried first, and what is left behind when somebody gives up."""

import json
import uuid
from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select

from thingprism.core.db import utcnow
from thingprism.core.reasons import reason
from thingprism.integrations.providers.base import (
    Descriptor,
    LoginMethod,
    Provider,
    ProviderKind,
    QuotaReading,
    Use,
)
from thingprism.integrations.providers.common import custom_tool
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts import keeper, quota, sign_ins
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.models import Account, QuotaState, SignIn
from thingprism.modules.accounts.service import provider
from thingprism.modules.devices import known_tools
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.models import Device, DeviceCustomTool
from thingprism.runner.protocol import CommandResult

from .conftest import OWNER, add_member, login_as
from .hub import BAD_KEY, GOOD_KEY, KEY_PROVIDER, OTHER_TOOL, TOOL, Computer, Hub

PROXY_PASSWORD = "canary-proxy-password"


def start(hub: Hub, **more: Any) -> dict[str, Any]:
    body = {"provider": TOOL, "method": "browser", "name": "工作", **more}
    return hub.call("POST", "/sign-ins", status=201, json=body)


def report(hub: Hub, sign_in: dict[str, Any], state: str, **more: Any) -> dict[str, Any]:
    """The computer reports how far the sign-in is; returns it as the page then sees it."""
    with hub.session() as session:
        begun = session.get_one(SignIn, uuid.UUID(sign_in["id"]))
        device = session.get_one(Device, begun.device_id)
        sign_ins.progress(session, device, sign_in["id"], {"state": state, **more})
    return hub.call("GET", f"/sign-ins/{sign_in['id']}")


def rows(hub: Hub, model: Any) -> int:
    with hub.session() as session:
        return session.scalar(select(func.count()).select_from(model)) or 0


def test_an_account_appears_when_its_sign_in_has_worked(hub: Hub) -> None:
    computer = hub.computer()

    begun = start(hub)

    assert begun["state"] == "starting" and begun["trace_id"]
    assert hub.call("GET", "/accounts") == [], "nothing in the list before it works"
    command = computer.command("sign_in")
    assert command.trace_id == begun["trace_id"]
    assert command.payload["account"]["id"] == begun["account_id"]
    assert (command.payload["method"], command.payload["proxy"]) == ("browser", None)

    link = "https://auth.example.com/authorize?state=abc"
    assert report(hub, begun, "waiting_browser", url=link)["url"] == link
    who = {"email": "chen@example.com", "plan": "Pro", "key": "k1", "hint": "5b3f…a91c"}
    done = report(hub, begun, "done", identity=who)

    assert done["state"] == "done" and done["url"] is None
    [account] = hub.call("GET", "/accounts")
    assert (account["id"], account["name"], account["email"]) == (begun["account_id"], "工作", who["email"])
    assert (account["plan"], account["status"], account["identity_hint"]) == ("Pro", "ok", "5b3f…a91c")
    assert account["is_default"] is True, "the first one of its tool"
    assert [login["account_id"] for login in account["logins"]] == [account["id"]]
    # Whatever the computer still says after the end changes nothing.
    late = report(hub, begun, "failed", reason={"code": "sign_in_timeout", "text": "x"})
    assert late["state"] == "done"
    trace = hub.call("GET", f"/logs/traces/{begun['trace_id']}")
    assert (trace[-1]["code"], trace[-1]["state"]) == ("sign_in.done", "ok")
    assert "account.created" in [e["action"] for e in hub.call("GET", "/audit")["items"]]


def test_a_wrong_paste_can_be_corrected(hub: Hub) -> None:
    computer = hub.computer()
    begun = start(hub, method="link")
    computer.commands()
    report(hub, begun, "waiting_paste", url="https://auth.example.com/x")

    text = "http://localhost:1455/?code=1"
    assert hub.call("POST", f"/sign-ins/{begun['id']}/paste", json={"text": text})["state"] == "checking"

    assert computer.command("sign_in_paste").payload["text"] == text
    why = {"code": "paste_no_code", "text": "这个地址里没有登录结果，等页面跳转之后再复制"}
    again = report(hub, begun, "waiting_paste", reason=why)
    assert again["message"]["code"] == "paste_no_code" and again["url"] == "https://auth.example.com/x"
    report(hub, begun, "done")
    refused = hub.refused("POST", f"/sign-ins/{begun['id']}/paste", json={"text": "x"})
    assert (refused["status"], refused["code"]) == (409, "sign_in_not_waiting")


def test_the_computers_answer_to_a_paste_reaches_the_page(hub: Hub) -> None:
    """The computer answers the paste itself, apart from its reports about the sign-in."""
    computer = hub.computer()
    begun = start(hub, method="link")
    computer.commands()
    report(hub, begun, "waiting_paste", url="https://auth.example.com/x")

    def paste(answer: dict[str, Any]) -> dict[str, Any]:
        body = {"text": "https://auth.example.com/x"}
        assert hub.call("POST", f"/sign-ins/{begun['id']}/paste", json=body)["state"] == "checking"
        command = computer.command("sign_in_paste")
        with hub.session() as session:
            told = CommandResult(id=command.id, ok=answer["ok"], result=answer)
            devices.answer(session, computer.id, told)
        return hub.call("GET", f"/sign-ins/{begun['id']}")

    wrong = reason("paste_first_link").model_dump()
    out = paste({"ok": False, "reason": wrong})
    assert (out["state"], out["message"]["code"]) == ("waiting_paste", "paste_first_link")
    out = paste({"ok": True, "reason": None})
    assert (out["state"], out["message"]) == ("checking", None), "the reports of the sign-in follow"
    report(hub, begun, "waiting_paste")
    out = paste({"ok": False, "reason": reason("sign_in_not_waiting").model_dump()})
    assert (out["state"], out["message"]["code"]) == ("failed", "sign_in_not_waiting")


def test_giving_up_leaves_nothing_behind(hub: Hub) -> None:
    computer = hub.computer()
    begun = start(hub)
    computer.commands()

    hub.call("DELETE", f"/sign-ins/{begun['id']}", status=204)

    kinds = {str(c.kind): c.payload for c in computer.commands()}
    assert kinds["sign_in_cancel"]["sign_in_id"] == begun["id"]
    assert kinds["forget_account"]["account_id"] == begun["account_id"]
    assert hub.refused("GET", f"/sign-ins/{begun['id']}")["status"] == 404
    assert rows(hub, Account) == 0


def test_a_failed_sign_in_says_why_and_can_be_tried_another_way(hub: Hub) -> None:
    hub.computer()
    begun = start(hub)
    failed = report(hub, begun, "failed", reason={"code": "sign_in_timeout", "text": "太久没有完成登录"})
    assert (failed["state"], failed["message"]["code"]) == ("failed", "sign_in_timeout")
    assert hub.call("GET", "/accounts") == []

    second = start(hub, method="device_code", account_id=begun["account_id"])

    assert second["account_id"] == begun["account_id"]
    assert report(hub, second, "waiting_code", user_code="K7QD-M2XP")["user_code"] == "K7QD-M2XP"
    report(hub, second, "done", identity={"email": "a@example.com"})
    assert len(hub.call("GET", "/accounts")) == 1
    # The code was for the user's eyes; the log does not keep it.
    assert "K7QD-M2XP" not in json.dumps(hub.call("GET", "/logs?limit=200"), ensure_ascii=False)


def test_only_the_newest_sign_in_of_an_account_counts(hub: Hub) -> None:
    computer = hub.computer()
    first = start(hub)
    computer.commands()
    second = start(hub, account_id=first["account_id"])
    assert hub.call("GET", f"/sign-ins/{first['id']}")["message"]["code"] == "sign_in_replaced"
    assert {c.kind for c in computer.commands()} == {"sign_in_cancel", "sign_in"}
    report(hub, first, "done")
    assert hub.call("GET", "/accounts") == [], "a report of the old one does not finish the new one"
    report(hub, second, "done")
    assert len(hub.call("GET", "/accounts")) == 1


def test_signing_in_again_keeps_the_account_and_notices_somebody_else(hub: Hub) -> None:
    hub.computer()
    begun = start(hub)
    report(hub, begun, "done", identity={"email": "a@example.com", "key": "k1"})
    account_id = begun["account_id"]
    hub.call("PATCH", f"/accounts/{account_id}", json={"name": "主力", "tags": ["重要"]})

    again = start(hub, account_id=account_id)
    done = report(hub, again, "done", identity={"email": "b@example.com", "key": "k2"})

    assert done["message"]["code"] == "sign_in_other_account"
    [account] = hub.call("GET", "/accounts")
    assert (account["id"], account["name"], account["tags"]) == (account_id, "主力", ["重要"])
    assert account["email"] == "b@example.com"


def test_the_same_person_is_not_added_twice_on_one_computer(hub: Hub) -> None:
    hub.computer()
    who = {"email": "a@example.com", "key": "k1"}
    report(hub, start(hub), "done", identity=who)
    second = report(hub, start(hub, name="又一次"), "done", identity=who)
    assert (second["state"], second["message"]["code"]) == ("failed", "sign_in_already_added")
    assert len(hub.call("GET", "/accounts")) == 1


def test_one_address_in_two_workspaces_is_two_accounts(hub: Hub) -> None:
    hub.computer()
    mine, company = ({"email": "a@example.com", "key": f"p1.{w}"} for w in ("w1", "w2"))
    report(hub, start(hub), "done", identity=mine | {"plan": "Plus"})
    second = report(hub, start(hub, name="公司"), "done", identity=company | {"workspace": "某某公司"})
    assert second["state"] == "done"
    shown = {a["name"]: a["vendor_workspace"] for a in hub.call("GET", "/accounts")}
    assert shown == {"工作": None, "公司": "某某公司"}
    both = [a["id"] for a in hub.call("GET", "/accounts")]
    body = {"name": "一起", "provider": TOOL, "account_ids": both}
    assert len(hub.call("POST", "/pools", status=201, json=body)["members"]) == 2
    for again in (company, {"email": "a@example.com", "key": "p1.w1"}):
        third = report(hub, start(hub, name="又一次"), "done", identity=again)
        assert third["message"]["code"] == "sign_in_already_added"


def test_one_from_before_is_not_claimed_to_be_the_same(hub: Hub) -> None:
    """Right after an upgrade an account has the person and not the workspace. It is read while somebody signs
    in to another one, and if that did not come about, nobody is told that the two are the same."""
    computer = hub.computer()
    report(hub, start(hub), "done", identity={"email": "a@example.com", "key": "p1"})
    [first] = hub.call("GET", "/accounts")
    hub.with_session(
        lambda s: quota.asked(
            s, hub.ws, uuid.UUID(first["id"]), utcnow() - timedelta(hours=1), utcnow() + timedelta(hours=1)
        )
    )
    begun = start(hub, name="公司")
    with hub.session() as session:
        due = session.get_one(QuotaState, uuid.UUID(first["id"])).next_at
    assert due is not None and due <= utcnow(), "looked at now, before the sign-in is over"
    company = {"email": "a@example.com", "key": "p1.w2"}
    refused = report(hub, begun, "done", identity=company)
    assert refused["state"] == "failed"
    assert (refused["message"]["code"], refused["message"]["params"]) == (
        "sign_in_maybe_added",
        {"name": "工作"},
    )
    reading = QuotaReading(source="x", observed_at=utcnow(), workspace="w1")
    hub.with_session(lambda s: accounts.record_quota(s, uuid.UUID(first["id"]), reading))
    assert report(hub, start(hub, name="公司"), "done", identity=company)["state"] == "done"
    untold = report(hub, start(hub, name="又一个"), "done", identity={"email": "a@example.com", "key": "p1"})
    assert untold["state"] == "done", "of two it could be either, so it is neither"
    assert computer.commands()


def test_a_tool_that_does_not_tell_the_workspace_any_more(hub: Hub) -> None:
    hub.computer()
    report(hub, start(hub), "done", identity={"email": "a@example.com", "key": "p1.w1"})
    untold = report(hub, start(hub), "done", identity={"email": "a@example.com", "key": "p1"})
    assert (untold["state"], untold["message"]["code"]) == ("failed", "sign_in_workspace_untold")


def test_a_reading_from_before_the_sign_in_is_not_held_against_it(hub: Hub) -> None:
    """It was asked for while the other workspace was signed in, and comes only now."""
    computer = hub.computer()
    begun = start(hub)
    report(hub, begun, "done", identity={"email": "a@example.com", "key": "p1.w1"})
    account = uuid.UUID(begun["account_id"])
    computer.commands()
    with hub.session() as session:
        assert keeper.ask(session, session.get_one(Account, account), hub.app.state.secret_box, utcnow())
    late = computer.command("quota")
    report(
        hub,
        start(hub, account_id=begun["account_id"]),
        "done",
        identity={"email": "a@example.com", "key": "p1.w2"},
    )
    answer = {"windows": [], "source": "x", "observed_at": utcnow().isoformat(), "workspace": "w1"}
    computer.answer(late, **answer)
    assert hub.row(account).status == "ok"
    with hub.session() as session:
        session.get_one(QuotaState, account).asked_at = None
        assert keeper.ask(session, session.get_one(Account, account), hub.app.state.secret_box, utcnow())
    computer.answer(computer.command("quota"), **answer)
    assert hub.row(account).status == "needs_login", "this one was asked for afterwards"


def test_signing_in_again_with_another_workspace_is_said(hub: Hub) -> None:
    hub.computer()
    begun = start(hub)
    company = {"email": "a@example.com", "key": "p1.w2", "workspace": "公司"}
    report(hub, begun, "done", identity=company)

    def again(**identity: str) -> tuple[str | None, str | None, str | None]:
        done = report(hub, start(hub, account_id=begun["account_id"]), "done", identity=identity)
        row = hub.row(uuid.UUID(begun["account_id"]))
        return (done["message"] or {}).get("code"), row.identity_key, row.vendor_workspace

    # An older version of the tool does not tell the workspace: nothing is known to be different.
    assert again(email="a@example.com", key="p1") == (None, "p1.w2", "公司")
    assert again(email="a@example.com", key="p1.w1") == ("sign_in_other_workspace", "p1.w1", None)
    assert again(email="b@example.com", key="p9") == ("sign_in_other_account", "p9", None)


def test_the_original_sign_in_of_a_computer_is_used_by_one_account(hub: Hub) -> None:
    computer = hub.computer()
    there = {"provider": TOOL, "email": "a@example.com", "plan": "Pro", "identity_hint": "5b…1c"}
    computer.set(sign_ins=[there])
    assert hub.call("GET", "/sign-ins/existing")[0]["account_id"] is None
    begun = start(hub, method="existing")
    assert computer.command("sign_in").payload["account"]["existing"] is True
    report(hub, begun, "done", identity={"email": "a@example.com"})

    [found] = hub.call("GET", "/sign-ins/existing")
    assert (found["provider"], found["email"]) == (TOOL, "a@example.com")
    assert found["account_id"] == begun["account_id"]
    refused = hub.refused("POST", "/sign-ins", json={"provider": TOOL, "method": "existing"})
    assert (refused["status"], refused["code"]) == (409, "existing_in_use")
    assert refused["params"] == {"name": "工作"}


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"provider": "nobody", "method": "browser"}, "provider_not_found"),
        ({"provider": KEY_PROVIDER, "method": "browser"}, "sign_in_method_unsupported"),
        ({"provider": "custom", "method": "api_key", "api_key": GOOD_KEY}, "base_url_missing"),
        ({"provider": TOOL, "method": "browser"}, "device_required"),
    ],
)
def test_what_cannot_begin_is_refused_with_a_reason(hub: Hub, body: dict[str, Any], code: str) -> None:
    assert hub.refused("POST", "/sign-ins", json=body)["code"] == code
    assert rows(hub, Account) == rows(hub, SignIn) == 0


def test_a_computer_that_is_offline_or_private_is_refused(hub: Hub) -> None:
    computer = hub.computer()
    computer.set(last_seen_at=utcnow() - timedelta(hours=1))
    body = {"provider": TOOL, "method": "browser"}
    assert hub.refused("POST", "/sign-ins", json=body)["code"] == "device_offline"

    add_member(hub.app, hub.workspace_id, "colleague@example.com", "admin")
    members = hub.call("GET", "/members")
    colleague = next(m["user_id"] for m in members if m["email"] == "colleague@example.com")
    laptop = hub.computer("同事的电脑", owner_id=uuid.UUID(colleague), embedded=False)
    body["device_id"] = str(laptop.id)
    assert hub.refused("POST", "/sign-ins", json=body)["code"] == "device_private"
    login_as(hub.client, "colleague@example.com")
    assert hub.call("POST", "/sign-ins", status=201, json=body)["state"] == "starting"


def test_nobody_waits_for_ever(hub: Hub) -> None:
    computer = hub.computer()
    begun = start(hub)
    computer.commands()
    now = utcnow()
    with hub.session() as session:
        sign_ins.sweep(session, now + timedelta(minutes=16))
    ended = hub.call("GET", f"/sign-ins/{begun['id']}")
    assert (ended["state"], ended["message"]["code"]) == ("failed", "sign_in_timeout")
    assert computer.command("sign_in_cancel")
    with hub.session() as session:
        sign_ins.sweep(session, now + timedelta(hours=2))
    assert rows(hub, Account) == 0


# ---------------------------------------------------------------- API keys


def test_an_api_key_is_tried_and_then_kept_sealed(hub: Hub) -> None:
    hub.serve_keys()

    done = start(hub, provider=KEY_PROVIDER, method="api_key", api_key=f" {GOOD_KEY} ", name="公司")

    assert done["state"] == "done"
    assert len(hub.asked) == 1 and GOOD_KEY in hub.asked[0].headers["authorization"]
    [account] = hub.call("GET", "/accounts")
    assert (account["kind"], account["use"], account["status"]) == ("api", "gateway", "ok")
    assert account["key_hint"] == f"…{GOOD_KEY[-4:]}" and GOOD_KEY not in json.dumps(account)
    row = hub.row(account["id"])
    assert row.secret_sealed and GOOD_KEY not in row.secret_sealed


def test_a_key_that_does_not_work_is_not_kept(hub: Hub) -> None:
    hub.serve_keys()
    failed = start(hub, provider=KEY_PROVIDER, method="api_key", api_key=BAD_KEY)
    assert failed["state"] == "failed" and failed["message"]["code"] == "try_key_refused"
    assert failed["help"]["code"] == "hint/try_key_refused", "and what to do about it"
    assert hub.call("GET", "/accounts") == []

    refused = hub.refused("POST", "/accounts", json={"provider": KEY_PROVIDER, "api_key": BAD_KEY})
    assert (refused["status"], refused["code"]) == (502, "try_key_refused")
    trace = hub.call("GET", f"/logs/traces/{refused['trace_id']}")
    assert [(e["code"], e["step"], e["state"]) for e in trace[-2:]] == [
        ("sign_in.start", "key", "failed"),
        ("sign_in.failed", None, "failed"),
    ]
    assert trace[-1]["reason"]["code"] == "try_key_refused" and trace[-1]["level"] == "error"
    assert BAD_KEY not in json.dumps(trace, ensure_ascii=False)
    body = {"provider": KEY_PROVIDER, "api_key": GOOD_KEY, "tags": ["公司"]}
    created = hub.call("POST", "/accounts", status=201, json=body)
    assert created["name"] == provider(KEY_PROVIDER).descriptor.name and created["tags"] == ["公司"]


# ---------------------------------------------------------------- one account, several logins


def test_another_tool_of_the_same_vendor_is_another_login_of_the_account(hub: Hub) -> None:
    hub.serve_keys()
    hub.computer()
    begun = start(hub)
    report(hub, begun, "done", identity={"email": "a@example.com"})
    first_id = begun["account_id"]
    hub.call("PATCH", f"/accounts/{first_id}", json={"tags": ["重要"], "note": "公司付费"})

    added = start(hub, provider=KEY_PROVIDER, method="api_key", api_key=GOOD_KEY, account_id=first_id)

    assert added["state"] == "done" and added["account_id"] != first_id
    [account] = hub.call("GET", "/accounts")
    assert account["id"] == first_id and account["vendor_id"] == "openai"
    uses = [(login["provider"], login["use"]) for login in account["logins"]]
    assert uses == [(TOOL, "work"), (KEY_PROVIDER, "gateway")]
    second = hub.row(added["account_id"])
    assert (second.name, second.tags, second.note) == ("工作", ["重要"], "公司付费")
    # Changing it through either login changes the whole account.
    hub.call("PATCH", f"/accounts/{added['account_id']}", json={"name": "主力", "paused": True})
    first = hub.row(first_id)
    assert (first.name, first.paused) == ("主力", True)
    body = {"provider": OTHER_TOOL, "method": "browser", "account_id": first_id}
    assert hub.refused("POST", "/sign-ins", json=body)["code"] == "sign_in_other_vendor"
    hub.call("DELETE", f"/accounts/{added['account_id']}/login", status=204)
    assert len(hub.call("GET", "/accounts")[0]["logins"]) == 1


# ---------------------------------------------------------------- through a proxy


def test_the_computer_gets_the_proxy_and_the_log_does_not(hub: Hub) -> None:
    computer = hub.computer()
    proxy = {"name": "东京", "kind": "socks5", "host": "jp1.proxy.example", "port": 1080}
    secret = {"username": "u1", "password": PROXY_PASSWORD}
    proxy_id = hub.call("POST", "/proxies", status=201, json={**proxy, **secret})["id"]
    begun = start(hub, proxy_id=proxy_id)

    sent = computer.command("sign_in").payload["proxy"]

    assert (sent["kind"], sent["host"], sent["password"]) == ("socks5", "jp1.proxy.example", PROXY_PASSWORD)
    shown = [
        begun,
        hub.call("GET", "/logs?limit=200"),
        hub.call("GET", "/audit"),
        hub.call("GET", "/accounts"),
    ]
    assert PROXY_PASSWORD not in json.dumps(shown, ensure_ascii=False)


# ---------------------------------------------------------------- on the vendor's own page


@pytest.fixture
def chat() -> Iterator[str]:
    """A provider of chat accounts: an official page in a window of ours."""
    descriptor = Descriptor(
        id="test_chat",
        name="Chat",
        vendor_id=provider(TOOL).descriptor.vendor_id,
        kind=ProviderKind.WEB,
        use=Use.CHAT,
        login_methods=(LoginMethod.WINDOW,),
    )
    found = registry._load()
    found[descriptor.id] = Provider(descriptor=descriptor)
    yield descriptor.id
    del found[descriptor.id]


def page(hub: Hub, account_id: str, signed_in: bool, plan: str | None = None) -> None:
    with hub.session() as session:
        accounts.page_state(session, uuid.UUID(account_id), signed_in, plan)


def test_signing_in_on_a_page_needs_no_computer(hub: Hub, chat: str) -> None:
    begun = start(hub, provider=chat, method="window")
    assert (begun["state"], hub.call("GET", "/accounts")) == ("waiting_browser", [])
    page(hub, begun["account_id"], False)
    assert hub.call("GET", f"/sign-ins/{begun['id']}")["state"] == "waiting_browser"

    page(hub, begun["account_id"], True, "Plus")

    assert hub.call("GET", f"/sign-ins/{begun['id']}")["state"] == "done"
    [account] = hub.call("GET", "/accounts")
    assert (account["use"], account["status"], account["plan"]) == ("chat", "ok", "Plus")
    assert (account["is_default"], account["pool_id"]) == (False, None)


def test_a_page_that_is_signed_out_is_noticed_and_signed_in_again(hub: Hub, chat: str) -> None:
    account_id = start(hub, provider=chat, method="window")["account_id"]
    page(hub, account_id, True, "Plus")
    page(hub, account_id, False)
    [account] = hub.call("GET", "/accounts")
    assert (account["status"], account["status_reason"]["code"]) == ("needs_login", "page_signed_out")
    page(hub, account_id, True)
    [account] = hub.call("GET", "/accounts")
    assert (account["status"], account["plan"]) == ("ok", "Plus"), "without a sign-in of ours too"


def test_a_sign_in_waits_while_its_page_is_open(hub: Hub) -> None:
    """In a browser it can hold a port that others need. The end after 15 minutes does not move."""
    computer = hub.computer()
    begun = start(hub)
    computer.commands()
    ends = begun["expires_at"]

    def later(minutes: float) -> None:
        with hub.session() as session:
            row = session.get_one(SignIn, uuid.UUID(begun["id"]))
            row.created_at -= timedelta(minutes=minutes)
            row.expires_at -= timedelta(minutes=minutes)
        with hub.session() as session:
            sign_ins.sweep(session, utcnow())

    for _ in range(5):
        later(2.5)
        assert hub.call("GET", f"/sign-ins/{begun['id']}")["state"] == "starting"
    assert hub.call("GET", f"/sign-ins/{begun['id']}")["expires_at"] < ends
    later(2.6)
    assert hub.call("GET", f"/sign-ins/{begun['id']}")["message"]["code"] == "sign_in_timeout"

    begun = start(hub)
    computer.commands()
    later(3.1)
    assert hub.call("GET", f"/sign-ins/{begun['id']}")["state"] == "failed", "nobody asked"
    assert computer.command("sign_in_cancel")


def test_a_person_waits_for_one_page_of_a_vendor(hub: Hub) -> None:
    computer = hub.computer()
    first, second = start(hub), start(hub)
    before = hub.call("GET", f"/sign-ins/{first['id']}")
    assert (before["state"], before["message"]["code"]) == ("cancelled", "sign_in_replaced")
    assert hub.call("GET", f"/sign-ins/{second['id']}")["state"] == "starting"
    assert [c.kind for c in computer.commands()] == ["sign_in", "sign_in_cancel", "sign_in"]

    third = start(hub, provider=OTHER_TOOL)
    assert hub.call("GET", f"/sign-ins/{second['id']}")["state"] == "starting", "another vendor's page"
    assert third["state"] == "starting"


def test_a_page_sign_in_that_was_given_up_adds_nothing(hub: Hub, chat: str) -> None:
    begun = start(hub, provider=chat, method="window")
    hub.call("DELETE", f"/sign-ins/{begun['id']}", status=204)
    page(hub, begun["account_id"], True)
    assert hub.call("GET", "/accounts") == [] and rows(hub, Account) == 0
    late = start(hub, provider=chat, method="window")
    with hub.session() as session:
        sign_ins.sweep(session, utcnow() + timedelta(minutes=16))
    page(hub, late["account_id"], True)
    assert hub.call("GET", "/accounts") == [], "an end is final"


# ---------------------------------------------------------------- into a pool


def test_a_pool_that_does_not_fit_is_refused_at_once(hub: Hub, chat: str) -> None:
    hub.computer()
    pool = hub.call("POST", "/pools", status=201, json={"name": "池", "provider": OTHER_TOOL})
    for body in (
        {"provider": TOOL, "method": "browser", "pool_id": pool["id"]},
        {"provider": chat, "method": "window", "pool_id": pool["id"]},
    ):
        assert hub.refused("POST", "/sign-ins", json=body)["code"] == "pool_other_provider"
    assert rows(hub, Account) == rows(hub, SignIn) == 0


def test_a_pool_that_is_gone_meanwhile_does_not_cost_the_sign_in(hub: Hub) -> None:
    hub.computer()
    pool = hub.call("POST", "/pools", status=201, json={"name": "池", "provider": TOOL})
    begun = start(hub, pool_id=pool["id"])
    hub.call("DELETE", f"/pools/{pool['id']}", status=204)
    done = report(hub, begun, "done", identity={"email": "a@example.com"})
    assert (done["state"], done["message"]["code"]) == ("done", "not_in_pool")
    assert hub.call("GET", "/accounts")[0]["pool_id"] is None


def test_what_others_keep_of_a_login_goes_with_it(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    heard: list[str] = []
    monkeypatch.setattr(accounts, "_removed", [lambda _session, row: heard.append(row.name)])
    account = hub.account("甲")
    hub.call("DELETE", f"/accounts/{account}", status=204)
    assert heard == ["甲"]


# ---------------------------------------------------------------- who may


def test_a_member_signs_in_again_but_puts_nothing_in_its_place(hub: Hub) -> None:
    hub.serve_keys()
    hub.computer()
    key = start(hub, provider=KEY_PROVIDER, method="api_key", api_key=GOOD_KEY)["account_id"]
    before = hub.row(key).secret_sealed
    add_member(hub.app, hub.workspace_id, "member@example.com", "member")
    people = {m["email"]: m["user_id"] for m in hub.call("GET", "/members")}
    member = uuid.UUID(people["member@example.com"])
    laptop = hub.computer("laptop", owner_id=member, embedded=False)
    own = str(hub.account("自己的", owner_id=member, computer=laptop))
    theirs = str(hub.account("所有者的", owner_id=uuid.UUID(people[OWNER["email"]])))
    login_as(hub.client, "member@example.com")

    other = f"{GOOD_KEY}-of-somebody-else"
    for body in (
        {"provider": KEY_PROVIDER, "method": "api_key", "api_key": other, "account_id": key},
        {"provider": KEY_PROVIDER, "method": "api_key", "api_key": other, "account_id": own},
        {"provider": TOOL, "method": "browser"},
    ):
        assert hub.refused("POST", "/sign-ins", json=body)["code"] == "permission_denied"
    again = {"provider": TOOL, "method": "browser"}
    assert (
        hub.refused("POST", "/sign-ins", json={**again, "account_id": theirs})["code"] == "account_not_found"
    )

    assert hub.row(key).secret_sealed == before
    assert hub.call("POST", "/sign-ins", status=201, json={**again, "account_id": own})["state"] == "starting"


# ---------------------------------------------------------------- tools somebody added


@pytest.fixture
def added(hub: Hub) -> Iterator[Callable[..., tuple[Computer, str]]]:
    """A computer with a tool that was added to it by a command, and the provider's ID."""
    ids: list[str] = []

    def add(variable: str | None, **device: Any) -> tuple[Computer, str]:
        computer = hub.computer(**device)
        with hub.session() as session:
            row = DeviceCustomTool(
                workspace_id=hub.ws,
                device_id=computer.id,
                name="我的工具",
                command="mytool --fast",
                home_variable=variable,
                path="/usr/local/bin/mytool",
            )
            session.add(row)
            session.flush()
            known_tools.learn(row, session.get_one(Device, computer.id))
            ids.append(custom_tool.provider_id(row.id))
        return computer, ids[-1]

    yield add
    for one in ids:
        registry.forget_custom(one)


def test_an_account_of_an_added_tool_is_there_at_once(hub: Hub, added: Any) -> None:
    """Who is signed in there can only be seen in the tool itself: nothing is asked and nothing claimed."""
    computer, tool = added("MYTOOL_HOME")
    assert tool in [p["id"] for p in hub.call("GET", "/providers")]
    assert "custom" in [v["id"] for v in hub.call("GET", "/vendors")]

    made = [start(hub, provider=tool, method="app", name=name) for name in ("一", "二")]

    assert [m["state"] for m in made] == ["done", "done"] and computer.commands() == []
    listed = [(a["name"], a["status"], a["device_id"]) for a in hub.call("GET", "/accounts")]
    assert listed == [("一", "unknown", str(computer.id)), ("二", "unknown", str(computer.id))]


def test_a_tool_that_keeps_one_sign_in_has_one_account(hub: Hub, added: Any) -> None:
    _, tool = added(None)
    assert start(hub, provider=tool, method="existing")["state"] == "done"
    again = {"provider": tool, "method": "existing"}
    assert hub.refused("POST", "/sign-ins", json=again)["code"] == "existing_in_use"


def test_an_added_tool_stays_on_its_computer(hub: Hub, added: Any) -> None:
    other = hub.computer("另一台", embedded=False)
    _, tool = added("MYTOOL_HOME")
    body = {"provider": tool, "method": "app", "device_id": str(other.id)}
    assert hub.refused("POST", "/sign-ins", json=body)["code"] == "tool_on_another_computer"


def test_a_tool_on_somebody_elses_computer_is_not_offered(hub: Hub, added: Any) -> None:
    add_member(hub.app, hub.workspace_id, "colleague@example.com", "admin")
    people = {m["email"]: uuid.UUID(m["user_id"]) for m in hub.call("GET", "/members")}
    theirs = people["colleague@example.com"]
    _, tool = added("MYTOOL_HOME", name="同事的电脑", owner_id=theirs, embedded=False)
    assert tool not in [p["id"] for p in hub.call("GET", "/providers")]
    refused = hub.refused("POST", "/sign-ins", json={"provider": tool, "method": "app"})
    assert refused["code"] == "device_required"
