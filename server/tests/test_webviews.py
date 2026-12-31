"""对话: whose page may be opened by whom, in which state it is, and what is taken in from it."""

import json
import re
import uuid
from collections.abc import Iterator
from typing import Any

import httpx2
import pytest
from pydantic import SecretStr

from thingprism.core import live
from thingprism.integrations.providers.base import PageReading
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts.models import Account
from thingprism.modules.proxies import service as proxies
from thingprism.modules.proxies.models import Proxy
from thingprism.modules.webviews import looking, service
from thingprism.modules.webviews.exits import exits

from .chat_site import FAKE
from .conftest import add_member, login_as, login_owner, runs_the_server
from .hub import Computer, Hub


@pytest.fixture(autouse=True)
def fake_vendor(monkeypatch: pytest.MonkeyPatch) -> None:
    registry.all()
    assert registry._found is not None
    monkeypatch.setitem(registry._found, FAKE.id, FAKE)


@pytest.fixture
def computer(hub: Hub) -> Computer:
    made = hub.computer()
    made.set(os="macOS 27.3")
    return made


@pytest.fixture
def account(hub: Hub, computer: Computer) -> str:
    with hub.session() as session:
        way = Proxy(
            workspace_id=hub.ws, name="纽约", kind="http", host="203.0.113.5", port=8080, state="ok",
            exit_country="US", exit_timezone="America/New_York", exit_locale="en-US",
        )  # fmt: skip
        session.add(way)
        session.flush()
        way_id = way.id
    return str(hub.account("聊天", provider=FAKE.id, proxy_id=way_id))


def open_page(hub: Hub, account: str) -> dict[str, Any]:
    return hub.call("POST", "/web-views", json={"account_id": account})


def now(hub: Hub) -> dict[str, Any]:
    [view] = hub.call("GET", "/web-views")
    return view


def test_a_page_opens_in_the_environment_of_its_account(hub: Hub, computer: Computer, account: str) -> None:
    view = open_page(hub, account)
    assert (view["state"], view["title"], view["host"], view["engine"]) == (
        "opening", "Fake Chat", "chat.fake.test", "browser",
    )  # fmt: skip
    command = computer.command("page_open")
    spec = command.payload
    assert spec["url"] == "http://chat.fake.test/" and spec["identity_id"] == account
    assert (spec["timezone"], spec["locale"], spec["proxy"]["host"]) == (
        "America/New_York",
        "en-US",
        "203.0.113.5",
    )
    assert "203.0.113.5" not in str(view), "the page of ours never learns the proxy's address"
    computer.answer(command, final=False, state="open")
    assert now(hub)["state"] == "open"
    computer.answer(command, state="closed", reason=None)
    assert (now(hub)["state"], now(hub)["reason"]) == ("closed", None)


def test_an_open_page_comes_to_the_front_instead_of_opening_twice(
    hub: Hub, computer: Computer, account: str
) -> None:
    open_page(hub, account)
    computer.answer(computer.command("page_open"), final=False, state="open")
    open_page(hub, account)
    act = computer.command("page_act").payload
    assert (act["action"], act["identity_id"]) == ("focus", account)
    hub.call("DELETE", f"/web-views/{now(hub)['id']}", status=204)
    assert computer.command("page_act").payload["action"] == "close"


def test_a_page_that_does_not_open_says_why(hub: Hub, computer: Computer, account: str) -> None:
    open_page(hub, account)
    why = {"code": "browser_missing", "text": "没有浏览器", "params": {}}
    computer.answer(computer.command("page_open"), ok=False, reason=why)
    assert (now(hub)["state"], now(hub)["reason"]["code"]) == ("closed", "browser_missing")


def test_nobody_else_opens_somebodys_page(hub: Hub, computer: Computer, account: str) -> None:
    add_member(hub.app, hub.workspace_id, "ann@example.com", "member")
    runs_the_server(hub.app, "ann@example.com")
    login_as(hub.client, "ann@example.com")
    view = open_page(hub, account)["id"]
    login_owner(hub.client)  # not even the owner of the workspace reads along
    assert hub.refused("POST", "/web-views", json={"account_id": account})["code"] == "page_private"
    assert hub.call("GET", "/web-views") == []
    assert hub.refused("DELETE", f"/web-views/{view}")["code"] == "page_private"
    assert hub.refused("POST", f"/web-views/{view}/signed-in")["code"] == "page_private"


def test_only_a_login_on_a_website_has_a_page(hub: Hub, computer: Computer) -> None:
    tool = hub.account()
    assert hub.refused("POST", "/web-views", json={"account_id": str(tool)})["code"] == "page_none"


# ---------------------------------------------------------------- the way out


def proxy_state(hub: Hub, account: str, **values: Any) -> None:
    with hub.session() as session:
        way = session.get_one(Proxy, session.get_one(Account, uuid.UUID(account)).proxy_id)
        for name, value in values.items():
            setattr(way, name, value)
        proxies.tell(session, way)


def test_without_its_proxy_no_page_opens(hub: Hub, computer: Computer, account: str) -> None:
    proxy_state(hub, account, state="down")
    assert hub.refused("POST", "/web-views", json={"account_id": account})["code"] == "proxy_down"
    assert computer.commands() == []


def test_an_open_page_is_cut_when_its_proxy_goes_and_goes_on_when_it_is_back(
    hub: Hub, computer: Computer, account: str
) -> None:
    open_page(hub, account)
    computer.answer(computer.command("page_open"), final=False, state="open")
    proxy_state(hub, account, state="changed", pending_exit={"ip": "192.0.2.1", "country": "JP"})
    held = computer.command("page_act").payload
    assert held["action"] == "hold" and "纽约" in held["text"]
    assert (now(hub)["state"], now(hub)["reason"]["code"]) == ("cut", "proxy_exit_moved")
    [source] = hub.call("GET", "/activity")["sources"]
    assert (source["kind"], source["state"], source["account_id"]) == ("chat", "cut", account)
    proxy_state(hub, account, state="ok", pending_exit=None)
    assert computer.command("page_act").payload["action"] == "resume"
    assert now(hub)["state"] == "open"


# ---------------------------------------------------------------- who is signed in


def status(hub: Hub, account: str) -> str:
    return hub.call("GET", f"/accounts/{account}")["status"]


def test_the_user_says_once_that_they_have_signed_in(hub: Hub, computer: Computer, account: str) -> None:
    with hub.session() as session:
        session.get_one(Account, uuid.UUID(account)).status = "needs_login"
    view = open_page(hub, account)
    computer.answer(computer.command("page_open"), final=False, state="open")
    assert view["applies"]["signed_in"] is False and status(hub, account) == "needs_login"
    assert hub.call("POST", f"/web-views/{view['id']}/signed-in")["signed_in"] is True
    assert status(hub, account) == "ok"


def test_a_new_login_joins_its_account_when_the_page_is_signed_in(hub: Hub, computer: Computer) -> None:
    begun = hub.call(
        "POST", "/sign-ins", status=201, json={"provider": FAKE.id, "method": "window", "name": "新"}
    )
    assert begun["state"] == "waiting_browser" and hub.call("GET", "/accounts") == []
    view = open_page(hub, begun["account_id"])
    hub.call("POST", f"/web-views/{view['id']}/signed-in")
    assert hub.call("GET", f"/sign-ins/{begun['id']}")["state"] == "done"
    assert [a["name"] for a in hub.call("GET", "/accounts")] == ["新"]


def test_what_a_page_shows_reaches_the_account(hub: Hub, computer: Computer, account: str) -> None:
    view = uuid.UUID(open_page(hub, account)["id"])

    def show(**seen: Any) -> dict[str, Any]:
        with hub.session() as session:
            service.read(session, view, PageReading.model_validate(seen))
        return hub.call("GET", f"/accounts/{account}")

    lines = ["Weekly limit resets on Jan 5", "40% used"]
    after = show(url="http://chat.fake.test/", composer_shown=True, lines=lines)
    assert after["status"] == "ok"
    assert [(w["kind"], w["remaining"]) for w in after["quota"]["windows"]] == [("week", 60)]
    again = show(url="http://chat.fake.test/", composer_shown=True, lines=["90% used"])
    assert again["quota"]["windows"] == after["quota"]["windows"], (
        "not more often than every quarter of an hour"
    )
    assert show(url="http://auth.fake.test/authorize")["status"] == "needs_login"


def test_a_removed_login_takes_its_page_data_along(hub: Hub, computer: Computer, account: str) -> None:
    open_page(hub, account)
    computer.commands()
    hub.call("DELETE", f"/accounts/{account}", status=204)
    assert computer.command("page_forget").payload["identity_id"] == account
    assert hub.call("GET", "/web-views") == []


# ---------------------------------------------------------------- told as it happens


@pytest.fixture
def told(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[Any]]:
    heard: list[Any] = []
    before = live.tell
    monkeypatch.setattr(
        service.live, "tell", lambda s, w, e, **more: (heard.append((e, more)), before(s, w, e, **more))
    )
    yield heard


def test_open_pages_are_sources_of_the_overview(
    hub: Hub, computer: Computer, account: str, told: list[Any]
) -> None:
    open_page(hub, account)
    command = computer.command("page_open")
    assert not [e for e, _ in told if e.kind == "activity.source"], "nothing is claimed before it is there"
    computer.answer(command, final=False, state="open")
    computer.answer(command, state="closed")
    states = [(event.source.kind, event.source.state) for event, _ in told if event.kind == "activity.source"]
    assert states == [("chat", "open"), ("chat", "gone")]
    assert all(more["user_id"] is not None for event, more in told if event.kind == "activity.source")


# ---------------------------------------------------------------- inside the desktop app

SHELL = {"X-Shell-Token": "shell-secret-of-this-start"}


@pytest.fixture
def in_app(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(hub.app.state.settings, "shell_token", SecretStr(SHELL["X-Shell-Token"]))
    yield
    exits.close_all()


def shell(hub: Hub, method: str, path: str, *, token: bool = True, **more: Any) -> Any:
    return hub.client.request(method, f"/api/shell/web-views{path}", headers=SHELL if token else {}, **more)


def direct_account(hub: Hub, name: str = "直连") -> str:
    return str(hub.account(name, provider=FAKE.id))


def open_in_app(hub: Hub, account: str) -> dict[str, Any]:
    return hub.call("POST", "/web-views", json={"account_id": account, "native": True})


def test_which_way_a_page_opens_depends_on_what_the_account_relies_on(
    hub: Hub, computer: Computer, account: str, in_app: None
) -> None:
    assert open_in_app(hub, account)["engine"] == "embedded", "in-app by default when safe behind a proxy"
    simple = open_in_app(hub, direct_account(hub))
    assert (simple["engine"], simple["applies"]["signed_in"]) == ("embedded", True)
    assert (
        hub.call("POST", "/web-views", json={"account_id": direct_account(hub, "b")})["engine"] == "browser"
    )
    hub.call("PATCH", f"/accounts/{account}/environment", json={"timezone": "America/New_York"})
    assert open_in_app(hub, account)["engine"] == "browser", "explicit time zone needs the browser"
    hub.call("PATCH", f"/accounts/{account}/environment", json={"engine": "embedded"})
    assert open_in_app(hub, account)["engine"] == "embedded", "the user's word counts"


@pytest.mark.parametrize(
    ("system", "engine"),
    [("macOS 27.3", "embedded"), ("Windows 11", "browser"), ("Ubuntu 24.04", "embedded")],
)
def test_inside_the_app_only_where_nothing_was_seen_to_pass_the_proxy(
    hub: Hub, computer: Computer, account: str, in_app: None, system: str, engine: str
) -> None:
    """Whatever the user has set, and whatever they have switched off. Without a proxy it is their choice."""
    computer.set(os=system)
    path = f"/accounts/{account}/environment"
    hub.call("PATCH", path, json={"engine": "embedded", "webrtc_proxy_only": False})
    view = open_in_app(hub, account)
    assert view["engine"] == engine
    assert (view["note"] and view["note"]["code"]) == (
        None if engine == "embedded" else "environment_not_measured"
    )
    direct = direct_account(hub)
    hub.call("PATCH", f"/accounts/{direct}/environment", json={"engine": "embedded"})
    assert (open_in_app(hub, direct)["engine"], open_in_app(hub, direct)["note"]) == ("embedded", None)


def test_only_the_shell_learns_the_way_out(hub: Hub, computer: Computer, account: str, in_app: None) -> None:
    hub.call("PATCH", f"/accounts/{account}/environment", json={"engine": "embedded"})
    view = open_in_app(hub, account)
    path = f"/{view['id']}"
    assert shell(hub, "GET", path, token=False).status_code == 404
    assert (
        hub.client.get(f"/api/shell/web-views{path}", headers={"X-Shell-Token": "guess"}).status_code == 404
    )
    told = shell(hub, "GET", path).json()
    assert told["data_key"] == uuid.UUID(account).hex and told["url"] == "http://chat.fake.test/"
    assert told["relay"]["username"] and told["relay"]["password"]
    everything = str(hub.call("GET", "/web-views")) + str(view)
    assert told["relay"]["password"] not in everything and str(told["relay"]["port"]) not in everything
    assert not [c for c in computer.commands() if c.kind == "page_open"], "no second window"


def test_a_page_in_the_app_is_open_when_the_shell_says_so(
    hub: Hub, computer: Computer, account: str, in_app: None
) -> None:
    hub.call("PATCH", f"/accounts/{account}/environment", json={"engine": "embedded"})
    path = f"/{open_in_app(hub, account)['id']}"
    relay = shell(hub, "GET", path).json()["relay"]
    assert shell(hub, "POST", f"{path}/state", json={"state": "open"}).status_code == 204
    assert now(hub)["state"] == "open"
    proxy_state(hub, account, state="changed", pending_exit={"ip": "192.0.2.1", "country": "JP"})
    assert now(hub)["state"] == "cut"
    way = f"http://{relay['username']}:{relay['password']}@127.0.0.1:{relay['port']}"
    held = httpx2.get("http://chat.fake.test/", proxy=way)
    assert held.status_code == 502 and held.headers["x-thingprism-error"] == "proxy_held"
    assert shell(hub, "GET", path).status_code == 409, "and it does not open again either"
    shell(hub, "POST", f"{path}/state", json={"state": "failed", "detail": "no view"})
    assert (now(hub)["state"], now(hub)["reason"]["code"]) == ("closed", "page_not_opened")
    with pytest.raises(httpx2.HTTPError):
        httpx2.get("http://chat.fake.test/", proxy=way)


def test_only_a_few_stay_open_in_the_app(
    hub: Hub, computer: Computer, in_app: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert service.AT_ONCE >= 12
    monkeypatch.setattr(service, "AT_ONCE", 5)
    accounts = [direct_account(hub, f"n{i}") for i in range(7)]
    for each in accounts:
        open_in_app(hub, each)
    open_in_app(hub, accounts[2])  # looked at again: closed later than the others
    still = [v["account_id"] for v in hub.call("GET", "/web-views") if v["state"] != "closed"]
    assert still == [accounts[2], accounts[6], accounts[5], accounts[4], accounts[3]]


def test_the_data_store_of_a_removed_account_is_named_to_the_shell(
    hub: Hub, computer: Computer, in_app: None
) -> None:
    account = direct_account(hub)
    open_in_app(hub, account)
    hub.call("DELETE", f"/accounts/{account}", status=204)
    key = uuid.UUID(account).hex
    assert shell(hub, "GET", "/cleared").json() == [key]
    assert shell(hub, "DELETE", f"/cleared/{key}").status_code == 204
    assert shell(hub, "GET", "/cleared").json() == []


def test_after_a_start_nothing_inside_the_app_is_open(hub: Hub, computer: Computer, in_app: None) -> None:
    open_in_app(hub, direct_account(hub))
    with hub.session() as session:
        service.after_a_start(session)
    assert now(hub)["state"] == "closed"


def test_the_script_is_one_and_reads_only() -> None:
    text = looking.script("50% used")
    assert not re.search(
        r"cookie|localStorage|sessionStorage|fetch\(|XMLHttp|\.click\(|\.value\s*=|innerHTML", text
    )
    assert json.dumps("50% used") in text
