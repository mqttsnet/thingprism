"""From an account to a page that may open: what is sent to the computer, and what stops it first."""

import uuid
from typing import Any

import pytest

from thingprism.modules.environments import service as environments
from thingprism.modules.environments.service import Owner
from thingprism.modules.proxies.models import Proxy

from .conftest import add_member, login_as, runs_the_server
from .hub import Computer, Hub


@pytest.fixture
def computer(hub: Hub) -> Computer:
    made = hub.computer()
    made.set(os="macOS 27.3")
    return made


def proxy(hub: Hub, **values: Any) -> uuid.UUID:
    known = {
        "name": "东京", "kind": "http", "host": "203.0.113.9", "port": 8080, "state": "ok",
        "exit_ip": "198.51.100.1", "exit_country": "JP", "exit_timezone": "Asia/Tokyo",
        "exit_locale": "ja-JP",
    }  # fmt: skip
    with hub.session() as session:
        row = Proxy(workspace_id=hub.ws, **(known | values))
        session.add(row)
        session.flush()
        return row.id


def change_proxy(hub: Hub, proxy_id: uuid.UUID, **values: Any) -> None:
    with hub.session() as session:
        row = session.get_one(Proxy, proxy_id)
        for name, value in values.items():
            setattr(row, name, value)


def environment(hub: Hub, account: uuid.UUID, **changes: Any) -> dict[str, Any]:
    path = f"/accounts/{account}/environment"
    return hub.call("PATCH", path, json=changes) if changes else hub.call("GET", path)


# ---------------------------------------------------------------- what the page 环境 shows


def test_an_environment_shows_what_is_chosen_and_what_is_used(hub: Hub, computer: Computer) -> None:
    account = hub.account(proxy_id=proxy(hub))
    shown = environment(hub, account)
    assert (shown["timezone"], shown["used_timezone"], shown["used_locale"]) == (None, "Asia/Tokyo", "ja-JP")
    assert (shown["geolocation"], shown["webrtc_proxy_only"], shown["used_engine"]) == (
        "deny",
        True,
        "browser",
    )
    assert shown["applies"]["timezone"] and not shown["applies"]["signed_in"]
    assert shown["device_id"] == str(computer.id) and shown["blocked"] is None and shown["check"] is None
    shown = environment(hub, account, timezone="Europe/Paris", on_ip_change="stop")
    assert (shown["used_timezone"], shown["used_locale"], shown["on_ip_change"]) == (
        "Europe/Paris",
        "ja-JP",
        "stop",
    )
    assert hub.call("GET", f"/accounts/{account}")["timezone"] == "Europe/Paris", "one place for both"


def test_what_a_system_cannot_do_is_not_claimed(hub: Hub, computer: Computer) -> None:
    computer.set(os="Windows 11")
    shown = environment(hub, hub.account(proxy_id=proxy(hub)))
    assert shown["applies"]["locale"] and not shown["applies"]["timezone"]


@pytest.mark.parametrize("wrong", [{"timezone": "Mars/Base"}, {"geolocation": "Paris"}, {"canvas": "random"}])
def test_nothing_else_can_be_set(hub: Hub, computer: Computer, wrong: dict[str, Any]) -> None:
    assert hub.refused("PATCH", f"/accounts/{hub.account()}/environment", json=wrong)["status"] == 422


def test_a_sign_in_is_changed_by_its_person_and_the_rest_by_who_manages(hub: Hub, computer: Computer) -> None:
    account = hub.account()
    add_member(hub.app, hub.workspace_id, "ann@example.com", "member")
    login_as(hub.client, "ann@example.com")
    assert environment(hub, account)["geolocation"] == "deny"
    assert (
        hub.refused("PATCH", f"/accounts/{account}/environment", json={"geolocation": "ask"})["status"] == 403
    )


def test_a_member_changes_the_environment_of_their_own_sign_in(hub: Hub, computer: Computer) -> None:
    add_member(hub.app, hub.workspace_id, "ann@example.com", "member")
    login_as(hub.client, "ann@example.com")
    ann = uuid.UUID(hub.client.get("/api/auth/me").json()["id"])
    account = hub.account(owner_id=ann)
    assert environment(hub, account, geolocation="ask")["geolocation"] == "ask"


def test_a_proxy_that_was_taken_back_stops_everything_whatever_is_set(hub: Hub, computer: Computer) -> None:
    add_member(hub.app, hub.workspace_id, "ann@example.com", "member")
    runs_the_server(hub.app, "ann@example.com")
    login_as(hub.client, "ann@example.com")
    ann = uuid.UUID(hub.client.get("/api/auth/me").json()["id"])
    account = hub.account(owner_id=ann, proxy_id=proxy(hub))
    shown = environment(hub, account, stop_when_proxy_down=False, stop_on_country_change=False)
    assert shown["blocked"]["code"] == "proxy_not_shared"
    refused = hub.refused("POST", f"/accounts/{account}/environment/check", json={})
    assert refused["code"] == "proxy_not_shared" and not computer.commands()


# ---------------------------------------------------------------- the check


def test_a_check_is_compared_with_what_was_set(hub: Hub, computer: Computer) -> None:
    account = hub.account(proxy_id=proxy(hub))
    started = hub.call("POST", f"/accounts/{account}/environment/check", json={})
    assert started["check"]["state"] == "running"
    command = computer.command("page_check")
    assert command.payload["timezone"] == "Asia/Tokyo" and command.payload["exit_url"].startswith("https://")
    assert command.payload["proxy"]["host"] == "203.0.113.9"
    seen = {
        "exit_ip": "198.51.100.77", "timezone": "Asia/Tokyo", "locale": "zh-CN", "dates": "ja",
        "webrtc": False,
        "browser": "Chrome 159", "canvas_hash": "4EF8CB89", "at": "2026-12-28T00:00:00Z",
    }  # fmt: skip
    computer.answer(command, seen=seen)
    check = environment(hub, account)["check"]
    assert check["state"] == "done" and check["seen"]["browser"] == "Chrome 159"
    assert check["differs"] == ["exit_ip", "locale", "webrtc"], "dates follow, the language does not"
    with hub.session() as session:
        found = environments.seen(session, hub.ws, computer.id, account)
        assert (found["canvas_hash"], found["webgl_hash"]) == ("4EF8CB89", None)


def test_a_check_that_fails_says_why_and_keeps_what_was_known(hub: Hub, computer: Computer) -> None:
    account = hub.account()
    path = f"/accounts/{account}/environment/check"
    hub.call("POST", path, json={})
    computer.answer(
        computer.command("page_check"), seen={"timezone": "Asia/Shanghai", "at": "2026-12-28T00:00:00Z"}
    )
    hub.call("POST", path, json={})
    why = {"code": "browser_missing", "text": "没有", "params": {}}
    computer.answer(computer.command("page_check"), ok=False, reason=why)
    check = environment(hub, account)["check"]
    assert (check["state"], check["reason"]["code"], check["seen"]["timezone"]) == (
        "failed", "browser_missing", "Asia/Shanghai",
    )  # fmt: skip


def test_a_check_goes_out_through_the_proxy_even_when_that_is_down(hub: Hub, computer: Computer) -> None:
    """To find out what is wrong with it. Never without it."""
    account = hub.account(proxy_id=proxy(hub, state="down"))
    hub.call("POST", f"/accounts/{account}/environment/check", json={})
    assert computer.command("page_check").payload["proxy"]["host"] == "203.0.113.9"


# ---------------------------------------------------------------- fail closed


def blocked(hub: Hub, account: uuid.UUID) -> str | None:
    why = environment(hub, account)["blocked"]
    return why and why["code"]


def test_a_proxy_that_is_down_opens_nothing_unless_the_user_wants_to_see_it(
    hub: Hub, computer: Computer
) -> None:
    way = proxy(hub, state="down")
    account = hub.account(proxy_id=way)
    assert blocked(hub, account) == "proxy_down"
    environment(hub, account, stop_when_proxy_down=False)
    assert blocked(hub, account) is None
    spec = _spec(hub, account, computer, way)
    assert spec.proxy is not None and spec.proxy.host == "203.0.113.9", "still the proxy, never without"


def test_another_country_waits_for_the_user(hub: Hub, computer: Computer) -> None:
    pending = {"ip": "192.0.2.1", "country": "US"}
    account = hub.account(proxy_id=proxy(hub, state="changed", pending_exit=pending))
    assert blocked(hub, account) == "proxy_exit_moved"
    environment(hub, account, stop_on_country_change=False)
    assert blocked(hub, account) is None


def test_another_address_waits_only_if_the_user_wants_that(hub: Hub, computer: Computer) -> None:
    way = proxy(hub)
    account = hub.account(proxy_id=way)
    _spec(hub, account, computer, way)
    change_proxy(hub, way, exit_ip="198.51.100.2")
    assert blocked(hub, account) is None, "told in the account, but it opens"
    environment(hub, account, on_ip_change="stop")
    assert blocked(hub, account) == "environment_ip_changed"
    assert hub.call("POST", f"/accounts/{account}/environment/accept-exit")["blocked"] is None


def _spec(hub: Hub, account: uuid.UUID, computer: Computer, way: uuid.UUID | None) -> Any:
    from thingprism.modules.devices.models import Device

    with hub.session() as session:
        box = hub.app.state.secret_box
        return environments.page_spec(
            session, box, Owner(hub.ws, account, "codex", way, None), session.get_one(Device, computer.id)
        )


# ---------------------------------------------------------------- the end


def test_a_removed_account_has_its_page_data_deleted_where_it_is(hub: Hub, computer: Computer) -> None:
    account, other = hub.account("a"), hub.account("b")
    _spec(hub, account, computer, None)
    hub.call("DELETE", f"/accounts/{account}", status=204)
    assert computer.command("page_forget").payload["identity_id"] == str(account)
    hub.call("DELETE", f"/accounts/{other}", status=204)
    assert not [c for c in computer.commands() if c.kind == "page_forget"], "no page of it was ever opened"


# ---------------------------------------------------------------- where the page of a sign-in opens


def sign_in(hub: Hub, **more: Any) -> dict[str, Any]:
    return {"provider": "codex", "method": "browser", "name": "公司", **more}


def test_a_sign_in_opens_in_the_accounts_own_window(hub: Hub, computer: Computer) -> None:
    way = proxy(hub)
    hub.call("POST", "/sign-ins", status=201, json=sign_in(hub, place="builtin", proxy_id=str(way)))
    place = computer.command("sign_in").payload["place"]
    page = place["page"]
    assert (page["timezone"], page["locale"], page["proxy"]["host"]) == ("Asia/Tokyo", "ja-JP", "203.0.113.9")
    assert page["url"] == "about:blank", "the address comes from the official program"


def test_a_sign_in_in_the_users_own_browser_says_which(hub: Hub, computer: Computer) -> None:
    hub.call("POST", "/sign-ins", status=201, json=sign_in(hub, place="system_browser", browser="safari"))
    assert computer.command("sign_in").payload["place"] == {"page": None, "browser": "safari"}


def test_a_sign_in_does_not_start_without_its_way_out(hub: Hub, computer: Computer) -> None:
    way = proxy(hub, state="changed", pending_exit={"ip": "192.0.2.1", "country": "US"})
    error = hub.refused("POST", "/sign-ins", json=sign_in(hub, place="builtin", proxy_id=str(way)))
    assert error["code"] == "proxy_exit_moved" and not computer.commands()
