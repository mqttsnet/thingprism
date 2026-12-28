"""Two at the same moment: both have looked, both write. See ``together.py``.

What is tried here went wrong once, or would be bad if it did."""

import uuid
from collections.abc import Callable
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import OperationalError

from thingprism.core.db import utcnow
from thingprism.core.reasons import reason
from thingprism.core.schemas import TokenCount
from thingprism.integrations.providers.registry import registry
from thingprism.modules.accounts import service as accounts
from thingprism.modules.accounts import sign_ins
from thingprism.modules.accounts.models import Account, Cooldown
from thingprism.modules.devices import service as devices
from thingprism.modules.devices.models import Device
from thingprism.modules.identity.models import User
from thingprism.modules.identity.schemas import PlatformRole
from thingprism.modules.pools.models import PoolMemberRow, PoolSuggestion
from thingprism.modules.proxies.models import Proxy
from thingprism.modules.sharing.models import Share
from thingprism.modules.usage import service as usage
from thingprism.modules.usage.models import UsageRecord
from thingprism.modules.usage.schemas import UsageReport
from thingprism.modules.workspace.models import Membership
from thingprism.modules.workspace.schemas import Role
from thingprism.runner.protocol import CommandResult, Kind

from .chat_site import FAKE
from .conftest import add_member, runs_the_server
from .hub import TOOL, Hub
from .llm_fakes import CHAT_USAGE, Script, chat_stream
from .test_gateway import OPENAI, ROUTER, Desk, desk, vendors
from .together import at_once, meeting, no_deadlock, person, statuses

__all__ = ["desk", "no_deadlock", "vendors"]
pytestmark = pytest.mark.usefixtures("no_deadlock")


def both(hub: Hub, *asks: tuple[str, str, Any]) -> list[Any]:
    """Each by somebody with a browser of their own."""
    base = f"/api/workspaces/{hub.workspace_id}"

    def by(client: TestClient, method: str, path: str, body: Any) -> Callable[[], Any]:
        return lambda: client.request(method, base + path, json=body)

    return at_once(*[by(person(hub.app), *ask) for ask in asks])


def members(hub: Hub, *names: str) -> list[str]:
    for name in names:
        add_member(hub.app, hub.workspace_id, f"{name}@example.com", "member")
    with hub.session() as session:
        ids = {email: str(id) for id, email in session.execute(select(User.id, User.email))}
    return [ids[f"{name}@example.com"] for name in names]


# ------------------------------------------------------------------ who may what


def test_one_link_lets_one_person_in(hub: Hub) -> None:
    link = hub.call("POST", "/invitations", status=201, json={"role": "admin"})

    def join(name: str) -> httpx2.Response:
        body = {"email": f"{name}@example.com", "display_name": name, "password": "correct horse battery"}
        return TestClient(hub.app).post(f"/api/invitations/{link['token']}/accept", json=body)

    with meeting(hub.app, at="memberships"):
        answers = at_once(lambda: join("ann"), lambda: join("bob"))
    assert statuses(answers) == [200, 410]
    assert len(hub.call("GET", "/members")) == 2


def test_two_owners_who_take_the_role_from_each_other_leave_one(hub: Hub) -> None:
    add_member(hub.app, hub.workspace_id, "second@example.com", "owner")
    ids = {member["email"]: member["user_id"] for member in hub.call("GET", "/members")}
    second, first = ids.pop("second@example.com"), ids.popitem()[1]
    ways = [(person(hub.app), second), (person(hub.app, "second@example.com"), first)]
    base = f"/api/workspaces/{hub.workspace_id}/members"
    with meeting(hub.app, at="memberships"):
        answers = at_once(
            *[lambda c=c, id=id: c.patch(f"{base}/{id}", json={"role": "member"}) for c, id in ways]
        )
    assert statuses(answers) == [200, 409]
    with hub.session() as session:
        left = select(func.count()).select_from(Membership).where(Membership.role == Role.OWNER)
        assert session.scalar(left) == 1


def test_two_super_admins_who_do_the_same_leave_one(hub: Hub) -> None:
    add_member(hub.app, hub.workspace_id, "second@example.com", "member")
    runs_the_server(hub.app, "second@example.com")
    with hub.session() as session:
        ids = {email: str(id) for id, email in session.execute(select(User.id, User.email))}
    second, first = ids.pop("second@example.com"), ids.popitem()[1]
    ways = [(person(hub.app), second), (person(hub.app, "second@example.com"), first)]
    with meeting(hub.app, at="users"):
        answers = at_once(
            *[
                lambda c=c, id=id: c.patch(f"/api/admin/users/{id}", json={"platform_role": "user"})
                for c, id in ways
            ]
        )
    assert statuses(answers) == [200, 409]
    with hub.session() as session:
        left = select(func.count()).select_from(User).where(User.platform_role == PlatformRole.SUPERADMIN)
        assert session.scalar(left) == 1


# ------------------------------------------------------------------ what there is only so much of


def test_a_seat_goes_to_one_person(hub: Hub) -> None:
    ann, bob = members(hub, "ann", "bob")
    body = {"provider": TOOL, "name": "Team", "places": 1}
    seat = hub.call("POST", "/team/seats", status=201, json=body)["id"]
    give = {"kind": "seat", "target_id": seat, "shared": True}
    with meeting(hub.app, at="shares"):
        answers = both(
            hub,
            ("PUT", "/team/shares", give | {"user_id": ann}),
            ("PUT", "/team/shares", give | {"user_id": bob}),
        )
    assert statuses(answers) == [204, 409]
    with hub.session() as session:
        assert session.scalar(select(func.count()).select_from(Share)) == 1


def test_what_is_given_twice_is_given_once(hub: Hub) -> None:
    (ann,) = members(hub, "ann")
    give = ("PUT", "/team/shares", {"kind": "toolkit", "user_id": ann, "shared": True})
    with meeting(hub.app, at="shares"):
        assert statuses(both(hub, give, give)) == [204, 204]


def test_the_sign_in_of_a_computer_is_taken_by_one_account(hub: Hub) -> None:
    computer = hub.computer()
    body = {"provider": TOOL, "method": "existing", "device_id": str(computer.id)}
    begun = [hub.call("POST", "/sign-ins", status=201, json=body)["id"] for _ in range(2)]

    def ends(number: str) -> None:
        with hub.app.state.session_factory.begin() as session:
            device = session.get_one(Device, computer.id)
            sign_ins.progress(session, device, number, {"state": "done", "identity": {"plan": "Plus"}})

    with meeting(hub.app, at="accounts"):
        assert at_once(*[lambda n=n: ends(n) for n in begun]) == [None, None]
    with hub.session() as session:
        assert session.scalar(select(func.count()).select_from(Account).where(Account.draft.is_(False))) == 1


def test_there_is_one_default_account(hub: Hub) -> None:
    first, second, third = (hub.account(name) for name in ("a", "b", "c"))
    hub.call("POST", f"/accounts/{first}/default")
    with meeting(hub.app, at="accounts"):
        answers = both(
            hub, ("POST", f"/accounts/{second}/default", None), ("POST", f"/accounts/{third}/default", None)
        )
    assert statuses(answers) == [200, 200]
    with hub.session() as session:
        assert session.scalar(select(func.count()).select_from(Account).where(Account.is_default)) == 1


def test_an_account_is_in_one_pool(hub: Hub) -> None:
    account = hub.account("Mine")
    new = {"provider": TOOL, "account_ids": []}
    pools = [hub.call("POST", "/pools", status=201, json={"name": n, **new})["id"] for n in ("A", "B")]
    with meeting(hub.app, at="pool_members"):
        answers = both(
            hub, *[("PUT", f"/pools/{id}/members", [{"account_id": str(account)}]) for id in pools]
        )
    assert statuses(answers) == [200, 200]
    with hub.session() as session:
        assert session.scalar(select(func.count()).select_from(PoolMemberRow)) == 1


def test_a_question_is_answered_once(hub: Hub) -> None:
    a, b = hub.account("a"), hub.account("b")
    body = {"name": "A", "provider": TOOL, "account_ids": [str(a), str(b)]}
    pool = hub.call("POST", "/pools", status=201, json=body)["id"]
    with hub.session() as session:
        session.add(
            PoolSuggestion(
                pool_id=uuid.UUID(pool), workspace_id=hub.ws, from_account_id=a, to_account_id=b,
                instance_ids=[], reason=reason("used_up"),
            )
        )  # fmt: skip
    yes = ("POST", f"/pools/{pool}/suggestion", {"accept": True})
    with meeting(hub.app, at="pool_suggestions"):
        assert statuses(both(hub, yes, yes)) == [200, 404]


# ------------------------------------------------------------------ what is made when it is needed first


@pytest.mark.parametrize(
    ("table", "path"),
    [
        ("gateway_settings", "/gateway"),
        ("usage_settings", "/team/settings"),
        ("proxy_settings", "/proxy-settings"),
        ("account_settings", "/account-settings"),
        ("log_settings", "/log-settings"),
    ],
)
def test_a_setting_is_saved_for_the_first_time_by_two(hub: Hub, table: str, path: str) -> None:
    now = hub.call("GET", path)
    body = {"enabled": True, "scope": "local"} if path == "/gateway" else now
    with meeting(hub.app, at=table):
        assert statuses(both(hub, ("PUT", path, body), ("PUT", path, body))) == [200, 200]


def test_two_changes_of_one_environment_are_both_kept(hub: Hub) -> None:
    path = f"/accounts/{hub.account('Mine')}/environment"
    with meeting(hub.app, at="account_environments"):
        answers = both(
            hub, ("PATCH", path, {"geolocation": "ask"}), ("PATCH", path, {"webrtc_proxy_only": False})
        )
    assert statuses(answers) == [200, 200]
    now = hub.call("GET", path)
    assert (now["geolocation"], now["webrtc_proxy_only"]) == ("ask", False)


def test_a_page_is_opened_once(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    registry.all()
    assert registry._found is not None
    monkeypatch.setitem(registry._found, FAKE.id, FAKE)
    computer = hub.computer()
    ask = ("POST", "/web-views", {"account_id": str(hub.account("Mine", provider=FAKE.id))})
    with meeting(hub.app, at="web_views"):
        assert statuses(both(hub, ask, ask)) == [200, 200]
    assert [str(command.kind) for command in computer.commands()].count("page_open") == 1


# ------------------------------------------------------------------ usage, and accounts that fail


def _report(number: str, source: Any = "tool") -> UsageReport:
    return UsageReport(
        source=source, provider="codex", external_id=f"{source}-{number}", response_id=number, model="m",
        conversation_id="c", at=utcnow(), tokens=TokenCount(input=10),
    )  # fmt: skip


def _tell(hub: Hub, reports: list[UsageReport]) -> int:
    with hub.app.state.session_factory.begin() as session:
        return usage.record(session, hub.ws, reports)


def test_usage_that_two_bring_is_counted_once_and_none_is_lost(hub: Hub) -> None:
    ways = [["a", "b", "c"], ["c", "b", "d"]]
    with meeting(hub.app, at="usage_records"):
        taken = at_once(*[lambda way=way: _tell(hub, [_report(n) for n in way]) for way in ways])
    assert sum(taken) == 4, taken
    with hub.session() as session:
        rows = session.scalars(select(UsageRecord.response_id)).all()
    assert sorted(rows) == ["a", "b", "c", "d"]


def test_one_answer_told_by_the_gateway_and_a_tool_counts_once(hub: Hub) -> None:
    with meeting(hub.app, at="usage_records"):
        at_once(lambda: _tell(hub, [_report("a", "gateway")]), lambda: _tell(hub, [_report("a", "tool")]))
    with hub.app.state.session_factory.begin() as session:
        usage.settle_twins(session, utcnow())
    with hub.session() as session:
        counted = select(UsageRecord.source).where(UsageRecord.superseded.is_(False))
        assert session.scalars(counted).all() == ["gateway"]


def test_every_failure_of_an_account_counts(hub: Hub) -> None:
    account = hub.account("Key", provider="openai")

    def fail() -> Any:
        with hub.app.state.session_factory.begin() as session:
            return accounts.failed(session, account, "m", "rate_limited", utcnow())

    with meeting(hub.app, at="cooldowns", people=4):
        found = at_once(*[fail] * 4)
    assert not [each for each in found if isinstance(each, BaseException)]
    with hub.session() as session:
        assert [row.streak for row in session.scalars(select(Cooldown))] == [4]


def test_an_account_fails_and_works_at_the_same_moment(hub: Hub) -> None:
    account = hub.account("Key", provider="openai")

    def tell(works: bool) -> None:
        with hub.app.state.session_factory.begin() as session:
            if works:
                accounts.succeeded(session, account, "m")
            else:
                accounts.failed(session, account, "m", "rate_limited", utcnow())

    tell(False)
    with meeting(hub.app, at="cooldowns"):
        assert at_once(lambda: tell(False), lambda: tell(True)) == [None, None]


def test_many_requests_go_on_with_the_next_account(desk: Desk) -> None:
    """The first says "too many" to all of them at the same moment."""
    many = 6
    desk.account("openai")
    desk.account("openrouter")
    desk.read_lists()
    key = desk.app()["key"]
    full = Script(body={"error": {"message": "Rate limit"}}, status=429, headers={"retry-after": "60"})
    desk.vendors.script(OPENAI, *[full] * many)
    desk.vendors.script(
        ROUTER, *[Script(chat_stream({"content": "x"}, usage=CHAT_USAGE)) for _ in range(many)]
    )
    with meeting(desk.hub.app, at="cooldowns", people=many):
        answers: list[httpx2.Response] = at_once(*[lambda: desk.ask(key)] * many)
    assert statuses(answers) == [200] * many


def test_what_a_computer_reports_is_not_lost(hub: Hub, monkeypatch: pytest.MonkeyPatch) -> None:
    """It meets the removal of the account, PostgreSQL ends one of the two, and a computer says it once."""
    computer = hub.computer()
    heard: list[Any] = []

    class Deadlock(Exception):
        sqlstate = "40P01"

    def handler(_session: Any, _device: Any, ref: str | None, _result: Any) -> None:
        heard.append(ref)
        if len(heard) < 3:
            raise OperationalError("UPDATE …", {}, Deadlock())

    monkeypatch.setitem(devices._results, "detect", [handler])
    with hub.session() as session:
        number = devices.send(session, computer.id, Kind.DETECT, {}, "r1")
    with hub.session() as session:
        devices.answer(session, computer.id, CommandResult(id=number, result={"ok": True}))
    assert heard == ["r1"] * 3


# ------------------------------------------------------------------ one goes while another comes


def test_a_proxy_goes_while_an_account_takes_it(hub: Hub) -> None:
    """Then either it stays, or the account has none. It never points to one that is gone."""
    with hub.session() as session:
        way = Proxy(workspace_id=hub.ws, name="p", kind="http", host="h.example", port=1, state="ok")
        session.add(way)
        session.flush()
        proxy = str(way.id)
    account = hub.account("Mine")
    with meeting(hub.app, at="proxies"):
        answers = both(
            hub, ("PATCH", f"/accounts/{account}", {"proxy_id": proxy}), ("DELETE", f"/proxies/{proxy}", None)
        )
    assert statuses(answers) in ([200, 409], [204, 404])


def test_what_nobody_has_thought_of_is_no_fault_of_the_server(hub: Hub) -> None:
    """Anything else that two do at once: nothing is changed, and the second is told to try again."""
    alias = ("POST", "/gateway/aliases", {"name": "fast", "alias_of": "gpt-5.5"})
    with meeting(hub.app, at="gateway_aliases"):
        answers = both(hub, alias, alias)
    assert all(status < 500 for status in statuses(answers)), [a.text for a in answers]
