"""What is left of an API key: asked of the service that says it, through the proxy or not at all."""

import json
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx2
import pytest
from sqlalchemy import select, text, update

from thingprism.core.db import utcnow
from thingprism.integrations.llm.balances import host_of, read
from thingprism.integrations.providers.base import QuotaReading, QuotaWindow
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts.keeper import AccountKeeper
from thingprism.modules.accounts.models import Account
from thingprism.modules.accounts.service import seal_context, usable
from thingprism.modules.notifications.models import Notification
from thingprism.modules.proxies.models import Proxy

from .conftest import add_member, login_as, login_owner
from .hub import Hub
from .together import at_once, meeting

KEY = "sk-canary-balance"
NOW = datetime(2027, 1, 1, 12, tzinfo=UTC)
UNIT = {"data": {"quota_per_unit": 500000, "quota_display_type": "CNY", "usd_exchange_rate": 1}}
"""As https://thingroute.com/api/status said in January 2027."""
GENERAL: dict[str, Any] = {
    "model_name": "general",
    "current_interval_used_percent": "8%", "current_interval_total_percent": "100%",
    "current_interval_status": 1, "end_time": 1796731215319,
    "current_weekly_used_percent": "19%", "current_weekly_total_percent": "100%",
    "current_weekly_status": 1, "weekly_end_time": 1797274352477,
}  # fmt: skip
PLAN: dict[str, Any] = {"model_remains": [GENERAL], "base_resp": {"status_code": 0, "status_msg": "success"}}
"""As in https://platform.minimax.cn/docs/m-plan/usage-rules."""


def deepseek(*amounts: tuple[str, str]) -> dict[str, Any]:
    infos = [
        {"currency": c, "total_balance": a, "granted_balance": "0", "topped_up_balance": a}
        for c, a in amounts
    ]
    return {"is_available": True, "balance_infos": infos}


def token(left: int, *, unlimited: bool = False, account: int | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {"object": "token_usage", "total_available": left, "unlimited_quota": unlimited}
    if account is not None:
        data["user_quota"] = {"total_available": account, "total_used": 0}
    return {"code": True, "message": "ok", "data": data}


def ask(provider: str, answers: dict[str, Any], base_url: str | None = None):
    """The reading, and what was asked. ``answers``: by path; a number is a status."""
    asked: list[httpx2.Request] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        asked.append(request)
        answer = answers[request.url.path]
        if isinstance(answer, int):
            return httpx2.Response(answer, json={"error": "x"})
        return httpx2.Response(200, text=answer if isinstance(answer, str) else json.dumps(answer))

    found = registry.get(provider)
    assert found is not None and found.balance is not None
    host = host_of(found.balance, base_url)
    assert host is not None
    return read(found.balance, host, KEY, None, NOW, transport=httpx2.MockTransport(handle)), asked


DS, KIMI, ROUTER = "/user/balance", "/v1/users/me/balance", "/api/v1/key"
TOKEN, SITE = "/api/usage/token/", {"/api/status": UNIT}


def kimi(left: float) -> dict[str, Any]:
    return {
        KIMI: {"code": 0, "data": {"available_balance": left, "voucher_balance": 0, "cash_balance": left}}
    }


@pytest.mark.parametrize(
    ("provider", "base_url", "answers", "amount", "host"),
    [
        ("deepseek", None, {DS: deepseek(("CNY", "110.00"))}, "¥110.00", "api.deepseek.com"),
        ("deepseek", None, {DS: deepseek(("CNY", "0.00"), ("USD", "5.5"))}, "$5.50", None),
        ("deepseek", None, {DS: deepseek(("CNY", "1.999"), ("USD", "5"))}, "¥1.99 · $5.00", None),
        ("deepseek", None, {DS: deepseek(("CNY", "0.00"))}, "¥0.00", None),
        ("kimi", None, kimi(49.58894), "¥49.58", "api.moonshot.cn"),
        ("kimi", "https://api.moonshot.ai/v1", kimi(-3.2), "-$3.20", "api.moonshot.ai"),
        ("openrouter", None, {ROUTER: {"data": {"limit_remaining": 12.5}}}, "$12.50", "openrouter.ai"),
        ("openrouter", None, {ROUTER: {"data": {"limit_remaining": None}}}, None, None),
        ("thingroute", None, {TOKEN: token(9_100_000)} | SITE, "¥18.20", "thingroute.com"),
        ("thingroute", None, {TOKEN: token(0, unlimited=True)}, None, None),
        ("thingroute", None, {TOKEN: token(0, unlimited=True, account=1_000_000)} | SITE, "¥2.00", None),
        ("thingroute", None, {TOKEN: token(5_000_000, account=1_000_000)} | SITE, "¥2.00", None),
    ],
)
def test_the_services_that_say_it(
    provider: str, base_url: str | None, answers: dict[str, Any], amount: str | None, host: str | None
) -> None:
    reading, asked = ask(provider, answers, base_url)
    assert reading.error is None and [w.amount for w in reading.windows] == ([amount] if amount else [])
    assert asked[0].headers["authorization"] == f"Bearer {KEY}"
    assert str(asked[0].url) == f"https://{host or asked[0].url.host}{next(iter(answers))}"
    assert all("authorization" not in r.headers for r in asked if r.url.path == "/api/status")


def test_two_currencies_are_low_when_both_are() -> None:
    reading, _ = ask("deepseek", {DS: deepseek(("CNY", "1.999"), ("USD", "5"))})
    assert reading.balance == 5


def test_a_plan_has_limits_and_no_amount() -> None:
    path = "/backend/account/token_plan/remains_percent"
    reading, asked = ask("minimax", {path: PLAN})
    assert str(asked[0].url) == f"https://api.minimax.cn{path}"
    assert [(w.kind, w.remaining) for w in reading.windows] == [("five_hour", 92), ("week", 81)]
    assert reading.windows[0].resets_at == datetime.fromtimestamp(1796731215.319, UTC)
    no_hours = GENERAL | {"current_interval_status": 3}
    reading, _ = ask("minimax", {path: PLAN | {"model_remains": [no_hours]}})
    assert [w.kind for w in reading.windows] == ["week"]
    reading, _ = ask("minimax", {path: {"base_resp": {"status_code": 1003}}})
    assert (reading.windows, reading.error) == ([], None), "a key that is paid by use has no plan"


@pytest.mark.parametrize(
    ("answer", "code"),
    [
        (401, "balance_refused"), (403, "balance_refused"), (429, "balance_busy"),
        (502, "balance_not_reached"),
        (302, "balance_unreadable"), ("<html>", "balance_unreadable"), ("[]", "balance_unreadable"),
        ({}, "balance_unreadable"), ({"balance_infos": []}, "balance_unreadable"),
        (deepseek(("CNY", "much")), "balance_unreadable"), (deepseek(("CNY", "NaN")), "balance_unreadable"),
    ],
)  # fmt: skip
def test_what_goes_wrong_is_said_and_is_no_zero(answer: Any, code: str) -> None:
    reading, _ = ask("deepseek", {"/user/balance": answer})
    assert reading.error is not None and (reading.error.code, reading.windows) == (code, [])


def test_only_the_vendors_own_address_is_asked() -> None:
    found = registry.get("deepseek")
    assert found is not None
    for address in ("https://relay.example/v1", "http://api.deepseek.com", "https://api.deepseek.com:8443",
                    "https://api.deepseek.com.evil.example"):  # fmt: skip
        assert host_of(found.balance, address) is None
    assert host_of(found.balance, "https://api.deepseek.com/v1") == "api.deepseek.com"
    assert host_of(None, None) is None


# ------------------------------------------------------------------ kept, shown and told


class Service:
    def __init__(self, hub: Hub) -> None:
        self.hub, self.asked, self.amount = hub, [], "18.20"
        self.fails: int | Exception | None = None
        self.proxies: list[Any] = []
        hub.app.state.outbound = type(hub.app.state.outbound)(transport=httpx2.MockTransport(self.handle))
        self.keeper = AccountKeeper(
            hub.app.state.session_factory, box=hub.app.state.secret_box, outbound=hub.app.state.outbound
        )

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.asked.append(f"{request.url.host}{request.url.path}")
        if request.url.path != "/user/balance":
            return httpx2.Response(200, json={"data": [{"id": "deepseek-chat"}]})
        if isinstance(self.fails, Exception):
            raise self.fails
        return httpx2.Response(self.fails or 200, json=deepseek(("CNY", self.amount)))

    @property
    def balances(self) -> int:
        return len([a for a in self.asked if a.endswith("/user/balance")])


@pytest.fixture
def service(hub: Hub) -> Service:
    return Service(hub)


def add(hub: Hub, **more: Any) -> uuid.UUID:
    number = uuid.uuid4()
    values = {"provider": "deepseek", "kind": "api", "login_method": "api_key", "status": "ok"}
    values |= {"name": "DeepSeek"} | more
    with hub.session() as session:
        sealed = hub.app.state.secret_box.seal(KEY, context=seal_context(number))
        session.add(
            Account(id=number, identity_id=number, workspace_id=hub.ws, secret_sealed=sealed, **values)
        )
    return number


def shown(hub: Hub, account: uuid.UUID) -> dict[str, Any]:
    return next(a for a in hub.call("GET", "/accounts") if a["id"] == str(account))


def amount(hub: Hub, account: uuid.UUID) -> str | None:
    quota = shown(hub, account)["quota"]
    return quota["windows"][0]["amount"] if quota and quota["windows"] else None


def test_it_is_read_seldom_and_a_failure_changes_no_number(hub: Hub, service: Service) -> None:
    account, now = add(hub), utcnow()
    service.keeper.tick(now)
    assert amount(hub, account) == "¥18.20" and service.balances == 1
    service.keeper.tick(now + timedelta(minutes=10))
    assert service.balances == 1, "a balance changes slowly"
    read_at = shown(hub, account)["quota"]["observed_at"]
    for fails, code in ((401, "balance_refused"), (httpx2.ConnectTimeout("x"), "balance_not_reached")):
        service.fails, now = fails, now + timedelta(hours=3)
        service.keeper.tick(now)
        quota = shown(hub, account)["quota"]
        assert quota["error"]["code"] == code and quota["observed_at"] == read_at
        assert amount(hub, account) == "¥18.20" and shown(hub, account)["status"] == "ok"
    service.fails, service.amount = None, "7"
    hub.call("POST", f"/accounts/{account}/refresh")
    assert amount(hub, account) == "¥7.00" and shown(hub, account)["quota"]["error"] is None


def test_nobody_waits_for_the_database_while_a_service_takes_its_time(hub: Hub, service: Service) -> None:
    """On SQLite one writer keeps out all others. What is asked here writes in between, or fails."""
    first, second = add(hub, status="needs_login"), add(hub, status="needs_login", name="Two")
    answer, written = service.handle, 0

    def slow(request: httpx2.Request) -> httpx2.Response:
        nonlocal written
        with hub.session() as session:
            sqlite = session.get_bind().dialect.name == "sqlite"
            session.execute(text("PRAGMA busy_timeout = 500" if sqlite else "SET LOCAL lock_timeout = 500"))
            try:
                session.execute(update(Account).values(note=f"{written}"))
            finally:
                if sqlite:  # the connection is used again
                    session.execute(text("PRAGMA busy_timeout = 30000"))
        written += 1
        return answer(request)

    hub.app.state.outbound = type(hub.app.state.outbound)(transport=httpx2.MockTransport(slow))
    hub.call("POST", f"/accounts/{first}/refresh")
    both = {"ids": [str(uuid.uuid4()), str(first), str(second)], "action": "refresh"}
    done = hub.call("POST", "/accounts/batch", json=both)
    assert done["done"] == both["ids"][1:] and len(done["skipped"]) == 1
    assert (amount(hub, first), amount(hub, second), written) == ("¥18.20", "¥18.20", 6)


def test_which_ones_are_not_asked(hub: Hub, service: Service) -> None:
    add(hub, base_url="https://relay.example/v1")
    add(hub, paused=True)
    add(hub, status="needs_login")
    add(hub, provider="openai")
    service.keeper.tick(utcnow())
    assert service.balances == 0


def test_never_without_the_proxy_it_has(hub: Hub, service: Service, monkeypatch: pytest.MonkeyPatch) -> None:
    with hub.session() as session:
        proxy = Proxy(
            workspace_id=hub.ws, name="x", kind="http", host="proxy.example", port=8080, state="down"
        )
        session.add(proxy)
        session.flush()
        proxy_id = proxy.id
    account = add(hub, proxy_id=proxy_id)
    service.keeper.tick(utcnow())
    assert service.asked == [] and amount(hub, account) is None
    with hub.session() as session:
        session.get_one(Proxy, proxy_id).state = "ok"
    used: list[Any] = []

    def reads(_balance: Any, _host: str, _key: str, proxy: Any, _now: datetime, **_: Any) -> Any:
        used.append(proxy)
        return ask("deepseek", {DS: 502})[0]

    monkeypatch.setattr("thingprism.integrations.llm.balances.read", reads)
    service.keeper.tick(utcnow() + timedelta(hours=1))
    assert [p.host for p in used] == ["proxy.example"]


def test_what_the_team_has_left_is_for_who_looks_after_its_keys(hub: Hub, service: Service) -> None:
    account = add(hub, balance_alert=10.0)
    service.keeper.tick(utcnow())
    assert (amount(hub, account), shown(hub, account)["balance_alert"]) == ("¥18.20", 10.0)
    add_member(hub.app, hub.workspace_id, "ann@example.com", "member")
    login_as(hub.client, "ann@example.com")
    text = json.dumps(hub.call("GET", "/accounts"))
    assert "18.20" not in text and "¥" not in text
    for row in hub.call("GET", "/accounts"):
        assert (row["quota"], row["balance_alert"]) == (None, None)
    login_owner(hub.client)


def test_it_is_told_once_until_it_is_topped_up(hub: Hub, service: Service) -> None:
    account, now = add(hub), utcnow()

    def told() -> list[str]:
        query = select(Notification.title).order_by(Notification.created_at)
        with hub.session() as session:
            return [title.rsplit(" ", 1)[-1] for title in session.scalars(query)]

    def reads(left: str) -> list[str]:
        nonlocal now
        service.amount, now = left, now + timedelta(hours=2)
        service.keeper.tick(now)
        return told()

    assert reads("3") == [], "nobody has asked for it"
    hub.call("PATCH", f"/accounts/{account}", json={"balance_alert": 10})
    assert reads("3") == ["¥3.00"] and reads("2") == ["¥3.00"]
    assert reads("50") == ["¥3.00"]
    assert reads("9.99") == ["¥3.00", "¥9.99"]
    hub.call("PATCH", f"/accounts/{account}", json={"balance_alert": None})
    assert reads("50") == reads("1")
    for wrong in (0, -1, "x"):
        assert hub.refused("PATCH", f"/accounts/{account}", json={"balance_alert": wrong})["status"] == 422


@pytest.mark.parametrize("what", ["balance", "plan"])
def test_two_readings_at_the_same_moment_tell_it_once(hub: Hub, what: str) -> None:
    """Somebody sets the amount and presses 刷新: the keeper is asking already."""
    account, now = add(hub, balance_alert=100.0), utcnow()
    with hub.session() as session:
        first = QuotaReading(source="balance", observed_at=now - timedelta(hours=1), balance=200.0)
        accounts.record_quota(session, account, first)
    windows = [QuotaWindow(kind="five_hour", remaining=1)] if what == "plan" else []
    left = 18.2 if what == "balance" else None

    def reads(second: int) -> None:
        at = now + timedelta(seconds=second)
        with hub.session() as session:
            reading = QuotaReading(source="balance", observed_at=at, balance=left, windows=windows)
            accounts.record_quota(session, account, reading, at)

    with meeting(hub.app, at="quota_states"):
        assert at_once(lambda: reads(0), lambda: reads(1)) == [None, None]
    with hub.session() as session:
        assert len(session.scalars(select(Notification)).all()) == 1


def test_another_key_has_another_balance(hub: Hub, service: Service) -> None:
    account = add(hub)
    service.keeper.tick(utcnow())
    assert amount(hub, account) == "¥18.20"
    hub.call("PATCH", f"/accounts/{account}", json={"api_key": "sk-another-key"})
    assert amount(hub, account) is None


def test_a_service_is_left_alone_also_near_the_limit_of_a_plan(hub: Hub) -> None:
    """A program on one's own computer is asked every minute then."""
    now, asked = utcnow(), 0
    soon = int((now + timedelta(minutes=5)).timestamp() * 1000)
    plan = GENERAL | {"current_interval_used_percent": "95%", "end_time": soon}

    def handle(request: httpx2.Request) -> httpx2.Response:
        nonlocal asked
        asked += request.url.path.endswith("/remains_percent")
        return httpx2.Response(200, json=PLAN | {"model_remains": [plan], "data": [{"id": "m"}]})

    hub.app.state.outbound = type(hub.app.state.outbound)(transport=httpx2.MockTransport(handle))
    add(hub, provider="minimax", last_used_at=now)
    keeper = AccountKeeper(
        hub.app.state.session_factory, box=hub.app.state.secret_box, outbound=hub.app.state.outbound
    )
    for minutes in (0, 2, 7, 29):
        keeper.tick(now + timedelta(minutes=minutes))
    assert asked == 1
    keeper.tick(now + timedelta(minutes=31))
    assert asked == 2


def test_a_plan_at_its_limit_does_not_stop_the_gateway(hub: Hub) -> None:
    """The service goes on with credits, and says itself when that is over."""
    path = "/backend/account/token_plan/remains_percent"
    used = GENERAL | {"current_interval_used_percent": "100%", "end_time": 4102444800000}
    empty: Callable[[httpx2.Request], httpx2.Response] = lambda request: httpx2.Response(  # noqa: E731
        200, json=PLAN | {"model_remains": [used]} if request.url.path == path else {"data": [{"id": "m"}]}
    )
    hub.app.state.outbound = type(hub.app.state.outbound)(transport=httpx2.MockTransport(empty))
    account = add(hub, provider="minimax")
    AccountKeeper(
        hub.app.state.session_factory, box=hub.app.state.secret_box, outbound=hub.app.state.outbound
    ).tick(utcnow())
    assert shown(hub, account)["quota"]["windows"][0]["remaining"] == 0
    with hub.session() as session:
        assert usable(session, hub.ws, account) is None
